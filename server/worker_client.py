"""Async supervision of one private native simulation subprocess per match."""
from __future__ import annotations
import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

from . import simulation_worker as ipc
from .state_projection import (_UNSET, resolve_mode, projection_request, validate_state,
                               PROJECTION_VERSION, STATE_MODES)

ROOT = Path(__file__).resolve().parents[1]


class WorkerError(RuntimeError):
    """Terminal worker failure; the coordinator must stop the affected match."""


class WorkerTimeout(WorkerError):
    pass


@dataclass(frozen=True)
class FrameResult:
    frame: int
    game_time_seconds: int
    state: dict


class _WindowsJob:
    """Unnamed owned job: an ungraceful parent exit also kills its worker."""
    def __init__(self, pid):
        self.handle = None
        if os.name != "nt":
            return
        import ctypes as c
        from ctypes import wintypes as w
        class Basic(c.Structure):
            _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
                        ("minimum_working_set", c.c_size_t), ("maximum_working_set", c.c_size_t),
                        ("active_processes", w.DWORD), ("affinity", c.c_size_t),
                        ("priority", w.DWORD), ("scheduling", w.DWORD)]
        class Counters(c.Structure):
            _fields_ = [(name, c.c_uint64) for name in ("reads", "writes", "other", "read_bytes", "write_bytes", "other_bytes")]
        class Limits(c.Structure):
            _fields_ = [("basic", Basic), ("io", Counters), ("process_memory", c.c_size_t),
                        ("job_memory", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]
        kernel = c.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]; kernel.CreateJobObjectW.restype = w.HANDLE
        kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]; kernel.SetInformationJobObject.restype = w.BOOL
        kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]; kernel.OpenProcess.restype = w.HANDLE
        kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]; kernel.AssignProcessToJobObject.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]; kernel.CloseHandle.restype = w.BOOL
        self.kernel = kernel
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise WorkerError(f"CreateJobObject failed: {c.get_last_error()}")
        process = None
        try:
            limits = Limits(); limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
            if not kernel.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)):
                raise WorkerError(f"SetInformationJobObject failed: {c.get_last_error()}")
            process = kernel.OpenProcess(0x0101, False, pid)  # SET_QUOTA | TERMINATE.
            if not process or not kernel.AssignProcessToJobObject(self.handle, process):
                raise WorkerError(f"AssignProcessToJobObject failed: {c.get_last_error()}")
        except BaseException:
            self.close()
            raise
        finally:
            if process: kernel.CloseHandle(process)

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


async def _spawn_worker(args, directory, environment, close_timeout):
    # Process creation can wait for disk and antivirus scans. Keep the loop
    # available for READY replies, other rooms and the preparation deadline.
    def launch():
        return subprocess.Popen(args, cwd=directory, env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            bufsize=0, close_fds=True)

    def discard(process):
        try:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=close_timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=close_timeout)
        finally:
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()

    loop = asyncio.get_running_loop()
    pending = loop.run_in_executor(None, launch)
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        # Cancelling the future cannot stop CreateProcess. Own its result
        # through shutdown, even if the server cancels this room a second time.
        async def finish(future):
            while not future.done():
                try:
                    await asyncio.shield(future)
                except asyncio.CancelledError:
                    continue
            return future.result()

        child = await finish(pending)
        await finish(loop.run_in_executor(None, discard, child))
        raise


def normalize_state(state):
    if not isinstance(state, dict) or type(state.get("frame")) is not int:
        raise WorkerError("invalid worker state")
    resources = state.get("resources")
    if not isinstance(resources, dict):
        raise WorkerError("invalid worker resource state")
    # JSON object keys are strings; restore NativeSimulation's integer army keys.
    state["resources"] = {int(army): values for army, values in resources.items()}
    return state


class SimulationWorker:
    def __init__(self, process, *, request_timeout, close_timeout, test_backend):
        self.process = process
        self.request_timeout, self.close_timeout = request_timeout, close_timeout
        self._test_backend = test_backend
        self._lock = asyncio.Lock()
        self._request_id = 0
        self._terminal = False
        self._closing = False
        self._cleanup_task = None
        self._cleanup_deadline = None
        self._job = None
        self._backend_owner = None
        self.native_pid = None
        self.runtime_info = None
        self.decoder_info = None
        self.state_mode = None
        self.state_projection_info = None
        self.state_projection_modes = None
        self.projection_version = None
        self.affinity_info = None
        self.frame = -1
        self.game_time_seconds = 0
        self.last_state = None
        self.last_response_bytes = None
        self.last_response_metadata_bytes = None
        self.last_response_payload_bytes = None
        self.failure = None
        self.game_data_sha256 = None
        self.dll_sha256 = None
        self.ai_info = self._bot_roster = self._prepared_bots = None
        self._stderr = deque(maxlen=8)  # At most eight 4096-byte chunks retained.
        self._stderr_lock = threading.Lock()
        self._io = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"ba-worker-{process.pid}")
        self._stderr_thread = threading.Thread(target=self._drain_stderr, name=f"ba-stderr-{process.pid}", daemon=True)
        self._stderr_thread.start()

    @classmethod
    async def create(cls, game_data, dll_path=None, *, startup_timeout=120.0, request_timeout=3.0,
                     close_timeout=2.0, working_directory=None, ai=None, _test_backend=False, backend=None,
                     snapshot_decoder_library=None, snapshot_decoder_sha256=None, state_mode=None,
                     owned_cpu_affinity=None):
        if state_mode is not None:
            resolve_mode(mode=state_mode)
        if owned_cpu_affinity is not None:
            from .worker_affinity import WindowsWorkerAffinity
            if type(owned_cpu_affinity) is not WindowsWorkerAffinity:
                raise ValueError("owned_cpu_affinity requires exact WindowsWorkerAffinity policy")
            if backend is not None:
                raise ValueError("Wine owned affinity requires a safe pre-CREATE Linux cpuset; unsupported")
            if os.name != "nt" or _test_backend:
                raise ValueError("owned affinity requires native Windows workers")
        if not isinstance(game_data, bytes) or not 1 <= len(game_data) <= ipc.MAX_PAYLOAD:
            raise ValueError("GameData must contain 1..32 MiB of raw bytes")
        if any(not isinstance(value, (int, float)) or not 0 < value <= 600
               for value in (startup_timeout, request_timeout, close_timeout)):
            raise ValueError("worker timeouts must be in (0,600] seconds")
        if backend is not None:
            from .wine_worker import WineWorkerBackend
            if not isinstance(backend, WineWorkerBackend) or _test_backend:
                raise ValueError('Wine workers require an explicit native WineWorkerBackend; synthetic controls are forbidden')
            if dll_path is None or working_directory is None:
                raise ValueError('Wine workers require explicit DLL and owned working directory paths')
        decoder_path = decoder_worker_path = None
        if snapshot_decoder_library is not None or snapshot_decoder_sha256 is not None:
            if _test_backend or (backend is None and os.name != 'nt'):
                raise ValueError('Rust snapshot decoder requires a native Windows worker or explicit Wine backend')
            from .rust_snapshot_decoder import verified_library_path
            decoder_path = verified_library_path(snapshot_decoder_library, snapshot_decoder_sha256)
            decoder_worker_path = str(decoder_path) if backend is None else backend.translate_path(decoder_path)
        if os.name != "nt" and not _test_backend and backend is None:
            raise WorkerError("production simulation workers require Windows x64")
        roster = None
        if ai is not None:
            from .worker_ai import AISetup, BotRoster
            if not isinstance(ai, AISetup) or _test_backend:
                raise ValueError('native AI requires an explicit AISetup and native worker')
            roster = BotRoster(game_data, ai.bots)
        # Keep native output in the caller's writable data directory while loading
        # only our module tree. Neither cwd, PYTHONPATH nor user site packages may
        # select a different worker. Works with a relocated embeddable runtime too.
        bootstrap = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('server.simulation_worker',run_name='__main__')"
        args = [sys.executable, "-I", "-S", "-B", "-u", "-c", bootstrap, str(ROOT), "--stdio"]
        if decoder_path is not None:
            args.extend(['--snapshot-decoder-library', str(decoder_path),
                         '--snapshot-decoder-sha256', snapshot_decoder_sha256])
        working_directory = Path(working_directory).resolve() if working_directory is not None else ROOT
        if not working_directory.is_dir(): raise ValueError('worker working directory must already exist')
        environment = os.environ.copy()
        if _test_backend:
            args.append("--test-backend")
            environment["BA_ENABLE_SYNTHETIC_WORKER_TESTS"] = "1"
        else:
            environment.pop("BA_ENABLE_SYNTHETIC_WORKER_TESTS", None)
        # Anonymous pipes avoid Windows Proactor's named-pipe requirements. Only
        # private I/O threads block on them; the coordinator event loop does not.
        metadata = {"dll_path": str(Path(dll_path).resolve())} if dll_path is not None else {}
        if ai is not None: metadata['ai'] = ai.wire()
        if state_mode is not None:
            metadata["state_projection"] = {"version": PROJECTION_VERSION, "step_mode": state_mode}
        nonce = owner = None
        if backend is None:
            process = await _spawn_worker(args, working_directory, environment, close_timeout)
        else:
            metadata['dll_path'] = backend.translate_path(Path(dll_path).resolve())
            if ai is not None:
                metadata['ai'] = {**metadata['ai'], 'directory': backend.translate_path(ai.directory)}
            nonce = secrets.token_hex(32)
            metadata['worker_nonce'] = nonce
            decoder_options = ({'snapshot_decoder_library': decoder_path,
                                'snapshot_decoder_sha256': snapshot_decoder_sha256}
                               if decoder_path is not None else {})
            process, owner = backend.launch(source_root=ROOT, working_directory=working_directory, **decoder_options)
        worker = None
        try:
            worker = cls(process, request_timeout=request_timeout, close_timeout=close_timeout, test_backend=_test_backend)
            worker._backend_owner = owner
            if owner is not None:
                loop = asyncio.get_running_loop()
                def exited():
                    try: loop.call_soon_threadsafe(worker._backend_exited)
                    except RuntimeError: pass  # Owner still cleans if the event loop has already ended.
                owner.on_exit(exited)
            if backend is None: worker._job = _WindowsJob(process.pid)
            if owned_cpu_affinity is not None:
                worker.affinity_info = owned_cpu_affinity.apply(process)
            async with worker._lock:
                response, payload = await worker._exchange(ipc.CREATE, -1, metadata, game_data, timeout=startup_timeout)
                expected = hashlib.sha256(game_data).hexdigest()
                identity_ok = response.get('pid') == process.pid
                if backend is not None:
                    from .native_simulation import SUPPORTED_DLL_SHA256
                    identity_ok = (type(response.get('pid')) is int and 0 < response['pid'] <= 0xffffffff
                        and isinstance(response.get('worker_nonce'), str)
                        and secrets.compare_digest(response['worker_nonce'], nonce)
                        and response.get('dll_sha256') == SUPPORTED_DLL_SHA256)
                if payload or not identity_ok or response.get("game_data_sha256") != expected:
                    raise WorkerError("worker CREATE identity/digest mismatch")
                if response.get("synthetic_test_backend") is not bool(_test_backend):
                    raise WorkerError("unexpected worker backend")
                decoder_info = response.get('snapshot_decoder', {'implementation': 'python'})
                expected_decoder = ({'implementation': 'rust', 'abi_version': 1,
                                     'library_sha256': snapshot_decoder_sha256, 'library_path': decoder_worker_path}
                                    if decoder_path is not None else {'implementation': 'python'})
                if (decoder_info != expected_decoder or
                        (decoder_path is not None and type(decoder_info.get('abi_version')) is not int)):
                    raise WorkerError('worker snapshot decoder identity mismatch')
                if state_mode is None:
                    if "state_projection" in response:
                        raise WorkerError("unexpected worker state projection selection")
                else:
                    try:
                        selected = projection_request(response.get("state_projection"))
                    except ValueError as error:
                        raise WorkerError("worker state projection identity mismatch") from error
                    if (selected != state_mode or response.get("state_projection_modes") != list(STATE_MODES)
                            or type(response.get("state_projection_modes")) is not list):
                        raise WorkerError("worker state projection capability/selection mismatch")
                runtime_info = response.get('runtime')
                if backend is not None:
                    if not (isinstance(runtime_info, dict) and runtime_info.get('os_name') == 'nt'
                            and runtime_info.get('pointer_bits') == 64
                            and all(isinstance(runtime_info.get(key), str) and 0 < len(runtime_info[key]) <= 4096
                                    for key in ('python_version', 'implementation', 'executable', 'platform'))):
                        raise WorkerError('invalid Wine worker runtime identity')
                ai_info = response.get('ai')
                if ai is None:
                    if ai_info is not None: raise WorkerError('unexpected worker AI')
                else:
                    from .ai_rules import SUPPORTED_AI_SHA256
                    if not (isinstance(ai_info, dict) and ai_info.get('bots') == ai.wire()['bots'] and
                            ai_info.get('dll_sha256') == SUPPORTED_AI_SHA256 and
                            isinstance(ai_info.get('manifest_sha256'), str) and len(ai_info['manifest_sha256']) == 64):
                        raise WorkerError('worker AI assignment/digest mismatch')
                    if backend is not None and ai_info['manifest_sha256'] != hashlib.sha256((ai.directory/'ai-rules.json').read_bytes()).hexdigest():
                        raise WorkerError('Wine worker AI manifest differs from coordinator assets')
                worker.ai_info, worker._bot_roster = ai_info, roster
                worker.native_pid = response['pid']
                worker.runtime_info = runtime_info
                worker.decoder_info = decoder_info
                worker.state_projection_info = (dict(response["state_projection"]) if state_mode is not None else None)
                worker.state_projection_modes = (list(response["state_projection_modes"]) if state_mode is not None else None)
                worker.state_mode = state_mode
                worker.projection_version = PROJECTION_VERSION if state_mode is not None else None
                worker.game_data_sha256 = expected
                worker.dll_sha256 = response.get("dll_sha256")
            return worker
        except BaseException as error:
            if worker is not None:
                worker.failure = str(error)
                await worker._abort()
            else:
                # Construction can fail after a successful spawn (for example
                # inability to start the stderr thread). Ownership must not wait
                # for a worker object to become publishable.
                try:
                    if owner is not None:
                        owner.request_stop()
                        await asyncio.to_thread(owner.close)
                    else:
                        if process.poll() is None: process.terminate()
                        try: await asyncio.to_thread(process.wait, timeout=close_timeout)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            await asyncio.to_thread(process.wait, timeout=close_timeout)
                finally:
                    for stream in (process.stdin, process.stdout, process.stderr): stream.close()
            raise

    @property
    def pid(self):
        return self.process.pid

    @property
    def closed(self):
        return self._terminal or self.process.poll() is not None

    @property
    def stderr_tail(self):
        with self._stderr_lock:
            return b"".join(self._stderr).decode("utf-8", "replace")

    @property
    def backend_statistics(self):
        """Hybrid clone/lifetime/cleanup evidence, available after worker close."""
        return self._backend_owner.statistics if self._backend_owner is not None else None

    def _backend_exited(self):
        if self._terminal:
            return
        if not self._closing:
            self.failure = self._backend_owner.failure or 'Wine guardian exited before requested worker close'
        task = asyncio.create_task(self._abort())
        def completed(result):
            if not result.cancelled():
                error = result.exception()
                if error is not None:
                    self.failure = self.failure or f'Wine worker cleanup failed: {error}'
        task.add_done_callback(completed)

    def _drain_stderr(self):
        while True:
            chunk = self.process.stderr.read(4096)
            if not chunk: return
            with self._stderr_lock:
                self._stderr.append(chunk)

    def _wire_exchange(self, packet, operation, request_id, frame):
        ipc.write_packet(self.process.stdin, packet)
        header = ipc.read_exact(self.process.stdout, ipc.HEADER.size)
        reply_op, flags, reply_id, reply_frame, metadata_size, payload_size = ipc.decode_header(header)
        if (reply_op, reply_id, reply_frame) != (operation | ipc.RESPONSE, request_id, frame):
            raise WorkerError("worker response operation/request/frame mismatch")
        metadata = ipc.decode_metadata(ipc.read_exact(self.process.stdout, metadata_size))
        payload = ipc.read_exact(self.process.stdout, payload_size)
        if flags:
            raise WorkerError(f"worker rejected request: {metadata.get('error')}: {metadata.get('message')}")
        self.last_response_metadata_bytes = metadata_size
        self.last_response_payload_bytes = payload_size
        self.last_response_bytes = ipc.HEADER.size + metadata_size + payload_size
        return metadata, payload

    async def _exchange(self, operation, frame, metadata=None, payload=b"", *, timeout=None):
        if self.closed:
            raise WorkerError(f"worker unavailable (exit={self.process.returncode}): {self.failure or 'closed'}")
        self._request_id += 1
        packet = ipc.encode_message(operation, self._request_id, frame, metadata, payload)
        try:
            pending = asyncio.get_running_loop().run_in_executor(self._io, self._wire_exchange,
                                                                 packet, operation, self._request_id, frame)
            return await asyncio.wait_for(pending,
                                          timeout if timeout is not None else self.request_timeout)
        except BaseException as error:
            self.failure = f"{type(error).__name__}: {error}"
            await self._abort()
            if isinstance(error, asyncio.CancelledError): raise
            if isinstance(error, TimeoutError):
                raise WorkerTimeout(f"simulation worker timed out on operation {operation}") from error
            if isinstance(error, WorkerError): raise
            raise WorkerError(f"simulation worker failed on operation {operation}: {error}") from error

    async def bot_inputs(self, frame):
        from .worker_ai import unpack_inputs
        async with self._lock:
            if self._bot_roster is None or type(frame) is not int or frame != self.frame + 1 or self._prepared_bots is not None:
                raise ValueError('bot inputs require one request before the next AI frame')
            response, payload = await self._exchange(ipc.BOT_INPUT, frame)
            try:
                if response.get('sha256') != hashlib.sha256(payload).hexdigest():
                    raise ValueError('bot input digest mismatch')
                inputs = unpack_inputs(payload)
                self._bot_roster.check_inputs(inputs)
            except (ValueError, KeyError, TypeError) as error:
                self.failure = str(error)
                await self._abort()
                raise WorkerError('invalid prepared bot inputs') from error
            self._prepared_bots = dict(inputs)
            return inputs

    async def process_frame(self, actions, dt_ms=None):
        from .native_simulation import _protobuf_header
        if not isinstance(actions, bytes) or not 1 <= len(actions) <= ipc.MAX_PAYLOAD:
            raise ValueError("InputActions must contain 1..32 MiB of raw bytes")
        frame, step = _protobuf_header(actions)
        if dt_ms is not None and dt_ms != step:
            raise ValueError("step differs from InputActions time step")
        async with self._lock:
            if frame != self.frame + 1:
                raise ValueError(f"expected frame {self.frame + 1}, received {frame}")
            if self._bot_roster is not None:
                if self._prepared_bots is None: raise ValueError('prepare bot inputs before STEP')
                self._bot_roster.check_frame(actions, self._prepared_bots)
            response, payload = await self._exchange(ipc.STEP, frame, {"dt_ms": step}, actions)
            try:
                selected = self.state_mode or "full"
                expected_keys = {"state", "game_time_seconds", "input_sha256"}
                if self.state_mode is not None:
                    expected_keys.update(("state_mode", "state_projection_version"))
                    self._check_projection_envelope(response, self.state_mode)
                if response.keys() != expected_keys:
                    raise WorkerError("worker STEP response keys differ")
                state = validate_state(response["state"], 31, selected, synthetic=self._test_backend,
                                       game_data_sha256=self.game_data_sha256, wire=True)
                seconds = response["game_time_seconds"]
                if payload or response.get("input_sha256") != hashlib.sha256(actions).hexdigest() or state["frame"] != frame or type(seconds) is not int:
                    raise WorkerError("worker step state/digest mismatch")
            except (KeyError, ValueError, TypeError, WorkerError) as error:
                self.failure = str(error)
                await self._abort()
                raise WorkerError("invalid completed-step response") from error
            self.frame, self.game_time_seconds, self.last_state = frame, seconds, state
            self._prepared_bots = None
            return FrameResult(frame, seconds, state)

    def _check_projection_envelope(self, response, mode):
        if (response.get("state_mode") != mode
                or type(response.get("state_projection_version")) is not int
                or response["state_projection_version"] != self.projection_version):
            raise WorkerError("worker state projection envelope mismatch")

    async def state(self, viewer=31, *, include_entities=_UNSET, mode=None):
        selected = resolve_mode(include_entities, mode)
        if type(viewer) is not int or not 0 <= viewer <= 31:
            raise ValueError("viewer must be in0..31")
        if mode is not None and self.state_mode is None:
            raise ValueError("explicit STATE requires negotiated projection")
        metadata = {"viewer": viewer, "mode": mode} if mode is not None else {
            "viewer": viewer, "include_entities": selected == "full"}
        async with self._lock:
            response, payload = await self._exchange(ipc.STATE, self.frame, metadata)
            try:
                if mode is not None:
                    self._check_projection_envelope(response, mode)
                expected_keys = ({"state", "state_mode", "state_projection_version"}
                                 if mode is not None else {"state"})
                if response.keys() != expected_keys:
                    raise WorkerError("worker STATE response keys differ")
                state = validate_state(response["state"], viewer, selected, synthetic=self._test_backend,
                                       game_data_sha256=self.game_data_sha256, wire=True)
                expected = 0xFFFFFFFF if self.frame == -1 and not self._test_backend else self.frame
                if payload or state["frame"] != expected: raise WorkerError("state frame differs")
                return state
            except (KeyError, ValueError, TypeError, WorkerError) as error:
                self.failure = str(error)
                await self._abort()
                raise WorkerError("invalid state response") from error

    async def snapshot(self, viewer=31):
        async with self._lock:
            response, payload = await self._exchange(ipc.SNAPSHOT, self.frame, {"viewer": viewer})
            if not payload or len(payload) > 16 * 1024 * 1024 or response.get("sha256") != hashlib.sha256(payload).hexdigest():
                self.failure = "invalid snapshot response"
                await self._abort()
                raise WorkerError(self.failure)
            return payload

    async def _test_control(self, action):
        if not self._test_backend: raise WorkerError("test controls disabled")
        async with self._lock:
            await self._exchange(ipc.TEST_CONTROL, self.frame, {"action": action})

    async def _cleanup(self):
        self._terminal = True
        # Terminate before closing pipe objects: another thread may be blocked
        # inside their read/write methods. Child exit releases those calls.
        try:
            if self._backend_owner is not None:
                self._backend_owner.request_stop()
                try:
                    await asyncio.to_thread(self._backend_owner.close, deadline=self._cleanup_deadline)
                except Exception as error:
                    self.failure = self.failure or f'Wine worker cleanup failed: {error}'
                    raise
            else:
                if self.process.poll() is None:
                    try: self.process.terminate()
                    except ProcessLookupError: pass
                try:
                    await asyncio.to_thread(self.process.wait, timeout=self.close_timeout)
                except subprocess.TimeoutExpired:
                    if self.process.poll() is None:
                        try: self.process.kill()
                        except ProcessLookupError: pass
                    await asyncio.to_thread(self.process.wait, timeout=self.close_timeout)
        finally:
            if self._job is not None: self._job.close()
            if self._backend_owner is not None:
                # Even if the default executor cannot allocate a cleanup thread,
                # the existing I/O thread must retire after owned pipe EOF.
                self._io.shutdown(wait=False, cancel_futures=True)
            try:
                await asyncio.to_thread(self._stderr_thread.join, self.close_timeout)
                await asyncio.to_thread(self._io.shutdown, wait=True, cancel_futures=True)
            finally:
                for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                    stream.close()

    async def _abort(self):
        self._terminal = True
        if self._backend_owner is not None and self._cleanup_deadline is None:
            self._cleanup_deadline = time.monotonic()+9.5
        if self._cleanup_task is None:
            self._cleanup_task = asyncio.create_task(self._cleanup())
        await asyncio.shield(self._cleanup_task)

    async def close(self):
        self._closing = True
        if self._backend_owner is not None and self._cleanup_deadline is None:
            self._cleanup_deadline = time.monotonic()+9.5
        def budget():
            if self._cleanup_deadline is None:
                return self.close_timeout
            # Preserve at least3s for kernel-scoped recovery. All phases share
            # the same deadline; repeated lock/ACK/process waits cannot reset it.
            return max(.001, min(self.close_timeout, self._cleanup_deadline-time.monotonic()-3))
        if self.closed:
            await self._abort()
            return
        acquired = False
        try:
            await asyncio.wait_for(self._lock.acquire(), budget())
            acquired = True
            if not self.closed:
                await self._exchange(ipc.CLOSE, self.frame, timeout=budget())
                await asyncio.to_thread(self.process.wait, timeout=budget())
        except (WorkerError, TimeoutError, subprocess.TimeoutExpired):
            pass  # A stuck destructor cannot prevent owned-process cleanup.
        finally:
            if acquired: self._lock.release()
            await self._abort()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.close()
