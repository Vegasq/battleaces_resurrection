"""Native public-match evidence for a bundled host and independently launched clients."""
import hashlib
import re


def require(value,message):
    if not value:raise AssertionError(message)


def recording_from_proof(files,proof):
    """Select exact already-validated bytes;directory order does not identify a match."""
    matches=[raw for raw in files if len(raw)==proof['bytes'] and hashlib.sha256(raw).hexdigest()==proof['sha256']]
    require(len(matches)==1,'validated native recording is missing or duplicated')
    return matches[0]


def native_queue_timing(log,*,full,ticket=1):
    starts=re.findall(rf'\[(\d+)\] Native search began: ticket={ticket} ',log)
    offers=re.findall(rf'\[(\d+)\] Public authoritative state: ticket={ticket} phase=1 [^\n]*elapsedMs=(\d+)',log)
    require(len(starts)==1 and offers,'native search/offer clock witnesses missing')
    elapsed=int(offers[0][0])-int(starts[0]);server_elapsed=int(offers[0][1])
    # STATE elapsed belongs to this ticket; a later entrant joins the oldest
    # ticket's offer before its own30s deadline. validate() binds that anchor.
    require((0<=elapsed<5000 if full else 0<=elapsed<=35000) and 0<=server_elapsed<=35000,
            'native search or server queue age outside expected range')
    return dict(native_offer_elapsed_ms=elapsed,authoritative_offer_elapsed_ms=server_elapsed)


def validate_native_selections(clients,frozen):
    """Bind alternating fresh/default and original-edited choices across team profiles.

    Native edit probes each export the fresh baseline before editing and
    their own saved selection afterward. Identical decks remain legal for two
    independent players; each authoritative seat must keep its declared choice.
    """
    count=len(clients)
    require(count in (3,4) and len({r['player'] for r in clients})==len({r['pid'] for r in clients})==count and
            len(frozen['humans'])==count and
            all(type(row['deck_edited']) is bool and row['deck_edited']==bool(index%2) for index,row in enumerate(clients)),
            'three or four independent profiles/processes with alternating deck setup required')
    choices={};baselines=[]
    for row in clients:
        if not row['deck_edited']:continue
        log=row.get('full_log',row['log'])
        captures={}
        for phase in ('before','after'):
            matches=list(re.finditer(rf'Dedicated deck smoke rematch-{phase} units=\[([\d,]+)\] abilities=\[([\d,]+)\]',log))
            require(len(matches)==1,'native selected deck export missing/duplicated')
            value=matches[0];units=[int(x) for x in value[1].split(',')];abilities=[int(x) for x in value[2].split(',')]
            require(len(units)==8 and all(units) and len(abilities)==4,'native selected deck export has wrong shape')
            captures[phase]=(value.start(),dict(units=units,active_ability_groups=abilities))
        intent=log.find('Public search intent:')
        require(captures['before'][0]<captures['after'][0]<intent and
                captures['before'][1]['units']!=captures['after'][1]['units'] and
                len(re.findall(r'DEDICATED REMATCH SMOKE automated native deck edit:[^\n]*full-valid=1',log))==1,
                'native deck selection was not saved before original public Play')
        baselines.append(captures['before'][1]);choices[row['player']]=captures['after'][1]
    require(all(value==baselines[0] for value in baselines),'fresh native default deck exports disagree')
    for row in clients:
        selected=choices.setdefault(row['player'],baselines[0])
        seats=[seat for seat,human in frozen['humans'].items() if human['profile']==row['player'] and human['name']==row['name']]
        require(len(seats)==1,'native selected deck lost its authenticated configured identity')
        seat=seats[0]
        require(frozen['decks'][seat]==selected['units'] and frozen['active_ability_groups'][seat]==selected['active_ability_groups'],
                'authoritative human seat differs from its original native selection')
    return choices


def validate_public_rewards(log,folder,mode,seat,match,result):
    """One finished public game on a fresh graduated diagnostic profile."""
    return validate_match_rewards(log,folder,mode,seat,[(match,result)])[0]


def validate_match_rewards(log,folder,mode,seat,outcomes):
    """Check every award in order and final persisted totals on a fresh profile."""
    contracts=re.findall(r'Contracts result: day=(\d+) win=(\d+) built=\d+ kills=\d+ bonus=(\d+) total=(\d+) credits=(\d+) balance=(\d+)',log)
    season=re.findall(r'Battle Pass result: mode=(\d+) frame=(\d+) earned=(\d+) xp=(\d+) tier=\d+ all=(\d+) match=([0-9a-f]+)',log)
    require(len(contracts)==len(season)==len(outcomes)>0,'expected one wallet and season award per match')
    require(len({key for key,_ in outcomes})==len(outcomes),'duplicate reward match')
    awards=[];points=0;earned=0;balance=300
    for (match,result),wallet_row,season_row in zip(outcomes,contracts,season,strict=True):
        frame=result['game_over_frame']
        winner=result['winning_alliance']
        require(result['complete'] and winner in (0,1) and frame>0,'missing native outcome for rewards')
        won=int(seat%2==winner)
        day,actual_win,bonus,total,credits,actual_balance=map(int,wallet_row)
        expected=min(frame//240,50)+(10 if won and frame>=1200 else 0)+bonus//5
        xp=min(frame*3//40,900)+bonus
        points+=bonus;earned+=xp;balance+=expected
        require(actual_win==won and total==points and credits==expected and actual_balance==balance,
                'credit award differs from match result or starting wallet')
        require(season_row==tuple(map(str,(mode,frame,xp,earned,0,match))),'season award differs from match result')
        awards.append(dict(seat=seat,won=bool(won),frame=frame,credits=credits,xp=xp,contract_bonus=bonus))
    wallet=(folder/'contracts-1.txt').read_text('ascii').split()
    require(len(wallet)==13 and wallet[:2]==['WC1',str(balance)] and wallet[3:5]==[str(day),str(points)]
            and wallet[-1]==match,'wallet not committed to the completed match')
    require((folder/'battle-pass-1.txt').read_text('ascii')==f'{earned} 0 {match}\n','season award not persisted')
    return awards


def validate_party_panel(leader,guest):
    # Each log comes from a separate process. Check order only within that process.
    for log,role,action in (
        (leader,'leader play=1 leave=1 cancel=0 pointer=Play','PUBLIC PARTY SMOKE leader panel Play'),
        (guest,'guest play=0 leave=1 cancel=0 pointer=Leave','Party member joined leader search:'),
    ):
        prefix='PUBLIC PARTY SMOKE panel role='
        require(log.count(prefix)==1 and prefix+role in log and log.index(prefix)<log.find(action),
                'party panel role, pointer hit or order differs')
    locks=re.findall(r'PUBLIC PARTY SMOKE guest matchmaking buttons locked=(\d+)',guest)
    require(locks==['3'] and 'guest matchmaking buttons locked=' not in leader,
            'guest matchmaking buttons not locked')


def validate_party(search,returned,clients):
    from server.community_protocol import PARTY,OPEN
    players=[r['player'] for r in clients]
    require(len(players)==2 and len(set(players))==2 and len(search)==2 and
            {s['player'] for s in search}==set(players),'party must enter search together')
    require(len(returned)==1 and returned[0]['phase']==OPEN and returned[0]['id'],'missing reopened party')
    for group in [*search,*returned]:
        require(group['id']==returned[0]['id'] and group['mode']==PARTY and
                group['host']==players[0] and group['members']==sorted(players),'party ownership or membership changed')
    validate_party_panel(clients[0]['log'],clients[1]['log'])
    for index,row in enumerate(clients):
        action='Party member joined leader search:' if index else 'PUBLIC PARTY SMOKE leader panel Play'
        require(row['log'].count(action)==1 and 'PUBLIC PARTY SMOKE two members ready' in row['log'],
                'missing or duplicate party Play')
    return dict(id=returned[0]['id'],leader=players[0],members=players)


def validate(events,clients,*,mode,ticket=1,expected_decks=None,party=False):
    from server.public_protocol import MODES
    total,slots=MODES[mode]
    require(not party or mode in (2,5) and len(clients)==2,'party requires two allies')
    humans=(0,2) if party else slots[:len(clients)]
    require(1<=len(clients)<=len(slots) and len({row['player'] for row in clients})==
            len({row['pid'] for row in clients})==len(clients),'independent public human clients required')
    if expected_decks is not None:
        require(set(expected_decks)=={r['player'] for r in clients} and len({tuple(d['units']) for d in expected_decks.values()})>=2,
                'declared independent human deck choices are missing or lack edited variation')
    offers=[e for e in events if e['event']=='public_match_offered']
    matches=[e for e in events if e['event']=='match_created']
    completed=[e for e in events if e['event']=='match_completed']
    entered=[e for e in events if e['event']=='public_queue_entered']
    require(len(offers)==len(matches)==len(completed)==1 and len(entered)==len(clients),'expected one bundled multiplayer match')
    require({event['profile'] for event in entered}=={row['player'] for row in clients},
            'queue timing identities differ from the authenticated human group')
    require(not any(e['event'] in ('match_aborted','worker_start_failed','worker_failed') for e in events),'bundled host reported a match failure')
    match=matches[0]['match'];offer=offers[0]
    require(match==offer['match']==completed[0]['match'] and matches[0]['mode']==mode and matches[0]['participants']==total,'bundled match identity/topology differs')
    require(set(offer['humans'])=={row['player'] for row in clients},'bundled identities split across offers')
    full=len(clients)==len(slots)
    waits=[(offer['perf_counter_ns']-row['perf_counter_ns'])/1e9 for row in entered]
    waits_ms={row['profile']:round(seconds*1000) for row,seconds in zip(entered,waits,strict=True)}
    require(min(waits)>=0,'public match offered before all players entered')
    require(offer['fallback']==(not full) and (0<=max(waits)<5 if full else 29<=max(waits)<=33),'real public queue deadline policy differs')
    frames={e['frame']:e['frame_payload_sha256'] for e in events if e['event']=='frame_queued' and e.get('match')==match}
    require(len(frames)>=600 and sorted(frames)==list(range(len(frames))),'authoritative frame journal incomplete')
    started=[e for e in events if e['event']=='worker_started' and e.get('match')==match]
    released=[e for e in events if e['event']=='worker_released' and e.get('match')==match]
    require(len(started)==len(released)==1 and started[0]['worker_pid']==released[0]['worker_pid'],'match worker did not release normally')
    native_states={(e['frame'],e['viewer']):e for e in events if e['event']=='native_snapshot' and e.get('match')==match}
    assignments=[];comparisons=[];timings={}
    for row in clients:
        log=row['log'].replace('\r','')
        assignments_=re.findall(rf'Public match assignment: ticket={ticket} match=([0-9a-f]{{32}}) mode=(\d+) count=(\d+) seat=(\d+) humans=(\d+) ',log)
        require(len(assignments_)==1,'native public assignment missing/duplicated')
        key,actual_mode,count,seat,mask=assignments_[0];seat=int(seat);assignments.append(seat)
        require(key==match and int(actual_mode)==mode and int(count)==total and seat in humans and int(mask)==sum(1<<s for s in humans),'native assigned topology differs')
        if expected_decks is not None:
            require(matches[0]['decks'][str(seat)]==expected_decks[row['player']]['units'],'native seat changed the independently declared selected deck')
        require(log.count('Public native match joined:')==log.count('PUBLIC QUEUE completed return:')==1 and
                'Public fallback accepted:' not in log and 'owner=local-practice' not in log,'native match bypassed remote ownership')
        require(f'Public native return: ticket={ticket} match={match} aborted=0 nativeIdle=1' in log and
                log.count('Client world acquired:')==log.count('owner=remote nativeIdle=1')==1,'native world was not returned exactly once')
        build=re.findall(r'LAN NORMAL BUILD smoke frame(\d+) slot(\d+)[^\n]*queued=1 commandQueueDelta=1',log)
        require(len(build)==1 and int(build[0][1])==seat and int(build[0][0])==300+100*seat,'ordinary native build did not queue')
        receipt=row['receipts'];require([int(r['frame']) for r in receipt]==list(range(len(frames))),'native receipt journal incomplete/out of order')
        require(all(r['pid']==str(row['pid']) and r['match']==match and r['sha256']==frames[int(r['frame'])] for r in receipt),'native frames differ from authoritative host')
        sample={(int(r['frame']),int(r['viewer'])):r for r in row['audit']};common=sorted(native_states.keys()&sample.keys())
        require(len(common)>=20,'insufficient common native/client observable-state samples')
        for key in common:
            actual=sample[key];expected=native_states[key]
            require(actual['canonical_fnv1a64'].lower()==expected['canonical_fnv1a64'],'native observable state disagrees with host')
        seconds=[int(value) for generation,value in re.findall(r'Native search timer: ticket=(\d+) seconds=(\d+)',log) if generation==str(ticket)]
        require(seconds and seconds[0]==0 and seconds==sorted(seconds),'native queue timer differs')
        end=log.index('PUBLIC QUEUE completed return:');gate=log.find('NATIVE QUIT owned gate released:')
        quit_=log.find('NATIVE QUIT owned menu verified:')
        require(end<gate<quit_,'native Quit bypassed completed match/idle gate')
        timing=native_queue_timing(log,full=full,ticket=ticket)
        if not full:
            # A party guest enters after receiving the leader's invitation to
            # search. The server timestamps entry before journaling it. Bind
            # each timer to its own ticket, then verify the full group deadline.
            age=timing['authoritative_offer_elapsed_ms']
            require(age+100>=waits_ms[row['player']] and timing['native_offer_elapsed_ms']+100>=age,
                    'native or authoritative wait shorter than this ticket')
            require(max(seconds)>=min(25,age//1000-1),'native queue timer differs')
        timings[row['player']]=timing
        comparisons.append(dict(seat=seat,name=row['name'],received_frames=len(receipt),common_state_samples=len(common),native_search_seconds=seconds,**timing))
    require(sorted(assignments)==sorted(humans),'duplicate/missing native human seat')
    if not full:
        oldest=min(entered,key=lambda event:event['perf_counter_ns'])['profile']
        require(timings[oldest]['authoritative_offer_elapsed_ms']>=30000 and
                timings[oldest]['native_offer_elapsed_ms']>=29900,
                'oldest authenticated ticket did not retain its complete public wait budget')
    if expected_decks is None:
        require(len({tuple(deck) for seat,deck in matches[0]['decks'].items() if int(seat) in humans})==len(clients),'independent native human deck selection was lost')
    return dict(match=match,mode=mode,human_seats=list(humans),bot_seats=sorted(set(range(total))-set(humans)),
                full_human_group=full,real_queue_waits_seconds=waits,frames=len(frames),clients=comparisons,
                result=completed[0]['result'],worker_pid=started[0]['worker_pid'],independent_full_state_proof=False)


def validate_bot_fill(events,frozen,worker_ai,replay,*,bot_seats):
    """Original bot identity/commands and supply; no entity-movement/render claim."""
    import zlib
    from server.ai_rules import SUPPORTED_AI_SHA256
    from server.game_data import decode_frame,decode_player_input
    from server.protobuf_wire import parse_fields
    from tools.verify_native_storage import replay_evidence
    proof=replay_evidence(replay)
    require(proof['game_data_sha256']==frozen['game_data_sha256'],'bot replay belongs to another match')
    roster=frozen['roster'];bots={row['slot']:row for row in roster if row['ai_profile_id']}
    require(len(bots)==len(bot_seats) and set(bots)==set(bot_seats) and
            len({row['player_id'] for row in roster})==len(roster),'bot roster identity/seat differs')
    require(worker_ai and worker_ai['dll_sha256']==SUPPORTED_AI_SHA256 and
            worker_ai['bots']=={str(seat):row['ai_profile_id'] for seat,row in bots.items()},
            'worker AI differs from frozen bot roster')
    identities={row['player_id']:seat for seat,row in bots.items()}
    commands={seat:0 for seat in bots};joins={seat:0 for seat in bots}
    raw=zlib.decompress(replay,-zlib.MAX_WBITS) # bounded structure admitted above
    for row in parse_fields(raw,max_bytes=16*1024*1024,max_fields=16384):
        if row.number!=2:continue
        frame=decode_frame(row.value)
        require(frame['frames_per_second']==20 and frame['timestep_ms']==50 and frame['speed']==1.0,
                'bot replay changed native simulation clock')
        for body in frame['players']:
            player=decode_player_input(body);identity=player['identity']
            if not identity['ai_profile_id']:continue
            seat=identities.get(identity['player_id'])
            require(seat is not None and identity['name']==bots[seat]['name'] and
                    identity['ai_profile_id']==bots[seat]['ai_profile_id'],'bot input changed frozen identity')
            for action in player['actions']:
                fields=parse_fields(action)
                require(len(fields)==1 and fields[0].wire_type==2 and fields[0].number in (1,3,5),'unexpected bot command kind')
                if fields[0].number==3:
                    require(frame['frame']==0,'bot joined after initial frame');joins[seat]+=1
                else:commands[seat]+=1
    result=[]
    for seat,bot in sorted(bots.items()):
        supply=max((event.get('resources',{}).get(str(seat),{}).get('current_supply',0) for event in events
                    if event['event']=='native_snapshot' and event.get('match')==frozen['match'] and event.get('viewer')==seat%2),default=0)
        require(joins[seat]==1 and commands[seat]>0 and supply>0,'filled AI seat did not join,issue commands and produce supply')
        result.append(dict(seat=seat,name=bot['name'],profile=bot['ai_profile_id'],
                           native_commands=commands[seat],native_max_supply=supply,join_commands=joins[seat]))
    return dict(bots=result,scope='Native worker assignments,recorded AI commands and host supply;not independent bot movement or pixels.')


def validate_loading_recovery(events,clients,*,fault,mode=1):
    return _validate_recovery(events,clients,fault=fault,stage='loading',mode=mode)


def validate_running_recovery(events,clients,*,fault,mode=1):
    return _validate_recovery(events,clients,fault=fault,stage='running',mode=mode)


def validate_outage_recovery(events,clients,outage,*,mode):
    """Both native clients lose a real relay TCP path and rejoin a new match."""
    require(mode==1 and len(clients)==2 and len({r['pid'] for r in clients})==2,
            'outage requires two independent public1 native clients')
    require(outage['control']['disconnected']==2 and outage['connect_ex']!=0 and
            outage['control']['port']>0 and outage['restored_seconds']-outage['started_seconds']>=2 and
            outage['before_retry']['sessions']==0,'owned TCP outage/restoration proof differs')
    created=[e for e in events if e['event']=='match_created']
    aborted=[e for e in events if e['event']=='match_aborted']
    completed=[e for e in events if e['event']=='match_completed']
    entered=[e for e in events if e['event']=='public_queue_entered']
    require(len(created)==2 and len(aborted)==len(completed)==1 and
            aborted[0]['match']==created[0]['match'] and
            completed[0]['match']==created[1]['match']!=created[0]['match'] and
            sorted(e['ticket'] for e in entered)==[1,1,2,2],
            'outage did not abort one match and complete one queued replacement')
    old=created[0]['match'];frames=[e for e in events if e['event']=='frame_queued' and e.get('match')==old]
    require(len(frames)>=601 and [e['frame'] for e in frames]==list(range(len(frames))),
            'outage interrupted before the authoritative running prefix')
    details=[]
    for row in clients:
        log=row['initial_log'].replace('\r','');whole=row['full_log'].replace('\r','')
        receipts=row['initial_receipts']
        require(f'match={old}' in log and len(receipts)>=601 and
                [int(r['frame']) for r in receipts]==list(range(len(receipts))) and
                len(receipts)<=len(frames),'native outage prefix missing or out of order')
        require(whole.count('Public search intent:')==2 and
                whole.count('Public native match joined:')==2 and
                whole.count('Client world acquired:')==2 and
                whole.count('owner=remote nativeIdle=1')==2 and
                'Public fallback accepted:' not in whole,
                'native outage recovery lost or duplicated its world/queue lifecycle')
        details.append(dict(pid=row['pid'],old_received_frames=len(receipts)))
    return dict(aborted_match=old,replacement_match=created[1]['match'],
                authoritative_old_frames=len(frames),clients=details,
                both_reconnected=True)


def validate_worker_shutdown(workers,events,*,fault=None):
    """Allow only a reaped, audited cancellation of the deliberately aborted worker."""
    result=[]
    for worker in workers:
        normal=worker['exit_code']==0 and worker['failure'] is None
        aborted=[e for e in events if e['event']=='match_aborted' and fault and e.get('match')==fault['match']]
        released=[e for e in events if e['event']=='worker_released' and fault and
                  e.get('match')==fault['match'] and e.get('worker_pid')==worker['pid']]
        cancelled=bool(fault and fault['stage']=='running' and worker['pid']==fault['worker_pid'] and
                       worker['exit_code']==1 and worker['failure']=='CancelledError: ' and len(aborted)==len(released)==1 and
                       not any(e['event']=='match_completed' and e.get('match')==fault['match'] for e in events))
        require(worker['reaped'] and (normal or cancelled),'native worker failed outside the exact owned running-abort cancellation')
        result.append(dict(pid=worker['pid'],exit_code=worker['exit_code'],expected_cancelled_request=cancelled,reaped=True))
    return result


def _validate_recovery(events,clients,*,fault,stage,mode):
    from server.public_protocol import MODES
    require(mode in MODES and len(clients)==2 and
            len({row['player'] for row in clients})==len({row['pid'] for row in clients})==2,
            'two independent native recovery clients required')
    total,seats=MODES[mode];human_seats=seats[:2]
    require(fault['peer_seats']==list(human_seats) and fault['victim']==clients[0]['player'],
            'recovery fault changed its human seats or disconnected identity')
    require(fault['stage']==fault['room_state']==stage,'fault occurred in the wrong match stage')
    if stage=='loading':
        require(fault['next_frame']==0 and fault['loaded']==[],'fault did not occur before loading finished/frames began')
    else:
        minimum=fault.get('after_frame',200)
        require(minimum in (200,600) and fault['next_frame']>=minimum+1 and len(fault['loaded'])==2 and fault['loaded']==fault['peer_seats'],
                'running fault preceded both loaded native clients/authoritative progress')
    old=fault['match'];created=[e for e in events if e['event']=='match_created']
    aborted=[e for e in events if e['event']=='match_aborted'];completed=[e for e in events if e['event']=='match_completed']
    require(len(created)==2 and len(aborted)==len(completed)==1 and created[0]['match']==aborted[0]['match']==old and
            created[1]['match']==completed[0]['match']!=old,'expected one aborted match and one distinct completed replacement')
    require(all(event.get('mode')==mode and event.get('participants')==total for event in created),
            'recovery changed the public mode or participant topology')
    frames=[e for e in events if e['event']=='frame_queued' and e.get('match')==old]
    if stage=='loading':require(not frames,'loading abort advanced authoritative simulation')
    else:
        require(len(frames)>=fault['next_frame'] and [e['frame'] for e in frames]==list(range(len(frames))),
                'running abort authoritative prefix missing/out of order')
    prefix_proofs=[]
    offers=[e for e in events if e['event']=='public_match_offered'];entries=[e for e in events if e['event']=='public_queue_entered']
    require(len(offers)==2 and len(entries)==4 and sorted(e['ticket'] for e in entries)==[1,1,2,2],'recovery duplicated or bypassed public queue tickets')
    released=[e for e in events if e['event']=='worker_released' and e.get('match')==old]
    require(len(released)==1 and released[0]['worker_pid']==fault['worker_pid'] and
            released[0]['perf_counter_ns']<created[1]['perf_counter_ns'],'replacement began before the old worker released')
    assignments=[]
    for index,row in enumerate(clients):
        log=row['initial_log'].replace('\r','');whole=row['full_log'].replace('\r','')
        assigned=re.findall(r'Public match assignment: ticket=1 match=([0-9a-f]{32}) mode=(\d+) count=(\d+) seat=(\d+) humans=(\d+) ',log)
        require(len(assigned)==1,'initial native recovery assignment missing/duplicated')
        key,assigned_mode,count,seat,mask=assigned[0];seat=int(seat);assignments.append(seat)
        require(key==old and int(assigned_mode)==mode and int(count)==total and seat in human_seats and
                int(mask)==sum(1<<value for value in human_seats),
                'initial native recovery human/alliance topology differs')
        if index==0:require(fault['victim_seat']==seat,'recovery fault disconnected a different native seat')
        if stage=='loading':require(not row['initial_receipts'],'aborted loading match delivered authoritative frames')
        else:
            receipt=row['initial_receipts'];hashes={e['frame']:e['frame_payload_sha256'] for e in frames}
            require('Offline world ready;' in log and minimum+1<=len(receipt)<=len(frames) and
                    [int(r['frame']) for r in receipt]==list(range(len(receipt))),
                    'running native client did not play a complete authoritative prefix')
            require(all(r['pid']==str(row['pid']) and r['match']==old and r['sha256']==hashes[int(r['frame'])] for r in receipt),
                    'running native receipt prefix differs from authoritative host')
            expected={(e['frame'],e['viewer']):e for e in events if e['event']=='native_snapshot' and e.get('match')==old}
            sample={(int(r['frame']),int(r['viewer'])):r for r in row['initial_audit']}
            common=sample.keys()&expected.keys()
            require(len(common)>=5 and all(sample[k]['canonical_fnv1a64'].lower()==expected[k]['canonical_fnv1a64'] for k in common),
                    'running native prefix lacks matching observable-state samples')
            prefix_proofs.append(dict(pid=row['pid'],received_frames=len(receipt),common_state_samples=len(common)))
            if minimum>=600:
                builds=re.findall(r'LAN NORMAL BUILD smoke frame(\d+) slot(\d+)[^\n]*queued=1 commandQueueDelta=1',log)
                assignment=re.findall(r'Public match assignment: ticket=1 [^\n]*seat=(\d+) ',log)
                require(len(builds)==len(assignment)==1 and int(builds[0][1])==int(assignment[0]) and
                        int(builds[0][0])==300+100*int(assignment[0]),'running disconnect preceded original native human build')
                prefix_proofs[-1]['native_build_frame']=int(builds[0][0])
        require(log.count('Client world acquired:')==log.count('owner=remote nativeIdle=1')==1 and
                whole.count('Client world acquired:')==whole.count('owner=remote nativeIdle=1')==2,'recovery leaked or duplicated a native world')
        require(log.count('Public search intent:')==1 and whole.count('Public search intent:')==2 and
                whole.count('Public native match joined:')==2 and 'Public fallback accepted:' not in whole and
                'owner=local-practice' not in whole,'recovery restarted/bypassed the remote match path')
        require('PUBLIC QUEUE SMOKE waiting for retry gate:' in log,'native retry was not externally gated after cleanup')
        if index==0:
            markers=('RECOVERY SMOKE invoking original disconnected modal OnConfirm','Dedicated Reconnect callback queued:',
                     'RECOVERY SMOKE original OnConfirm returned; modalStillOwned=1 queued=1','Dedicated retry modal released on later update:',
                     'Dedicated session reset: match='+old,'Client world released: generation=1 owner=remote nativeIdle=1',
                     'Public intent retired: ticket=1 reason=connection lost after match acceptance nativeIdle=1 disconnect=1')
            positions=[log.find(marker) for marker in markers]
            require(all(a>=0 and b>a for a,b in zip(positions,positions[1:])),'victim original modal/deferred cleanup order differs')
            deferred=re.search(r'Dedicated retry modal released on later update: requested=(\d+) current=(\d+)',log)
            require(deferred and int(deferred[1])<int(deferred[2]),'victim cleanup reentered the original modal callback')
            require(whole.count('PUBLIC QUEUE completed return:')==1,'victim treated the lost connection as a normal result')
            require('identity=public-error:1' in row['log'] and 'reason=public search restarted' in row['log'],'replacement retained victim error notice')
        else:
            require(f'Public native return: ticket=1 match={old} aborted=1 nativeIdle=1' in log and
                    whole.count('PUBLIC QUEUE completed return:')==2 and 'Dedicated Reconnect callback queued:' not in whole,
                    'survivor failed authoritative abort or reconnected unnecessarily')
    require(sorted(assignments)==list(human_seats),'recovery duplicated or lost a native human seat')
    result=dict(aborted_match=old,replacement_match=completed[0]['match'],aborted_authoritative_frames=len(frames),
                retired_worker_pid=fault['worker_pid'],native_worlds_per_client=2,same_native_processes=True)
    if stage=='running':result['aborted_clients']=prefix_proofs
    return result


def validate_replays(files,*,frozen,frames,loading_abort=False,running_abort_frames=None):
    """Keep original aborted recordings distinct from completed gameplay."""
    import zlib
    from server.protobuf_wire import parse_fields,get_uint
    from tools.verify_native_storage import replay_evidence
    running=running_abort_frames is not None
    require(not running or not loading_abort and type(running_abort_frames) is int and running_abort_frames>=201,
            'running replay prefix bound invalid or incompatible with loading abort')
    recovering=loading_abort or running
    require(len(files)==(2 if recovering else 1),'native replay file count differs from completed/aborted attempts')
    completed=[];aborted=[]
    for raw in files:
        proof=replay_evidence(raw,allow_empty_actions=loading_abort)
        if proof['input_action_messages']==0:
            require(loading_abort and proof['game_data_sha256']==frozen[0]['game_data_sha256'],
                    'zero-frame replay does not belong to the original loading-aborted match')
            aborted.append(proof);continue
        initial=running and proof['game_data_sha256']==frozen[0]['game_data_sha256']
        if initial:
            require(1<=proof['input_action_messages']<=running_abort_frames,'aborted replay exceeds received native frame prefix')
        else:
            require(proof['input_action_messages']==frames and proof['game_data_sha256']==frozen[-1]['game_data_sha256'],
                    'completed replay differs from the authoritative replacement recording')
        # The bounded structural reader above already admits this exact stream.
        data=zlib.decompress(raw,-zlib.MAX_WBITS)
        actions=[f.value for f in parse_fields(data,max_bytes=16*1024*1024,max_fields=16384) if f.number==2]
        require(all(get_uint(action,1)==index for index,action in enumerate(actions)),'native replay frames are not contiguous')
        (aborted if initial else completed).append(proof)
    require(len(completed)==1 and len(aborted)==int(recovering),'native replay roles are missing or duplicated')
    result=dict(completed=completed[0],aborted_loading=aborted[0] if loading_abort else None,files=len(files))
    if running:result['aborted_running']=aborted[0]
    return result


def validate_waiting_cancel(events,clients,selections,*,frozen,before_retry,mode=2):
    """R02 public modes: cancellation before any world, same choices and a new ticket.

    The caller separately validates the complete ticket2 match, replay, native
    Quit, production TLS count and owned-job cleanup. This check cannot replace
    those proofs or count physical button input as observed.
    """
    require(mode in (1,2,5),'waiting cancellation requires an admitted public mode')
    require(len(clients)==1,'waiting cancellation requires one native client')
    row=clients[0];profile=row['player'];log=row.get('full_log',row['log'])
    counts=('rooms','retired','entries','offers','cleanup','active_workers')
    require(all(type(before_retry.get(k)) is int and before_retry[k]==0 for k in counts) and
            before_retry.get('sessions')==1,'cancelled search retained server ownership')
    entered=[(i,e) for i,e in enumerate(events) if e['event']=='public_queue_entered']
    retired=[(i,e) for i,e in enumerate(events) if e['event']=='public_ticket_retired' and e.get('ticket')==1]
    require(len(entered)==2 and [e['ticket'] for _,e in entered]==[1,2] and
            all(e['profile']==profile and e['mode']==mode for _,e in entered),'cancel retry ticket/profile/mode changed')
    require(len(retired)==1 and entered[0][0]<retired[0][0]<entered[1][0] and
            retired[0][1]['profile']==profile and retired[0][1]['reason']=='search cancelled',
            'server did not retire the first waiting ticket before retry')
    require(not any(e['event'] in ('public_match_offered','match_created','worker_started','frame_queued')
                    for e in events[:entered[1][0]]),'cancelled ticket acquired a match or worker')
    require(len(selections)==2 and [s['ticket'] for s in selections]==[1,2] and
            all(s['profile']==profile and s['mode']==mode and s['full_loadout'] is True for s in selections),
            'both original complete loadouts must be observed')
    def appearance(value):
        slots=value['slots'];pairs=list(slots.items()) if isinstance(slots,dict) else slots
        require(isinstance(pairs,list) and len(pairs)==17 and all(isinstance(p,(list,tuple)) and len(p)==2 for p in pairs),
                'complete cosmetic slot pairs required')
        normalized=[]
        for key,item in pairs:
            require(type(key) is int or type(key) is str and key.isdecimal(), 'invalid cosmetic slot key')
            require(type(item) is int and item>=0, 'invalid cosmetic item')
            normalized.append((int(key),item))
        require({key for key,_ in normalized}==set(range(1,18)), 'missing or duplicate cosmetic slot')
        return value['catalog_sha256'],sorted(normalized)
    first,second=selections
    require(first['deck']==second['deck'] and len(first['deck'])==8 and
            appearance(first['cosmetics'])==appearance(second['cosmetics']),
            'cancellation lost chosen deck or cosmetics')
    seats=[s for s,human in frozen['humans'].items() if human['profile']==profile]
    require(len(seats)==1 and frozen['decks'][seats[0]]==first['deck'] and
            appearance(frozen['cosmetics'][seats[0]])==appearance(first['cosmetics']),'replacement world lost chosen loadout')
    edited=re.findall(r'Dedicated deck smoke rematch-after units=\[([\d,]+)\] abilities=\[([\d,]+)\]',log)
    require(len(edited)==1 and [int(x) for x in edited[0][0].split(',')]==first['deck'] and
            [int(x) for x in edited[0][1].split(',')]==frozen['active_ability_groups'][seats[0]] and
            log.index('Dedicated deck smoke rematch-after')<log.index('Public search intent:'),
            'original saved native edit not bound to both tickets and final abilities')
    require(log.count('Public search intent:')==2 and log.count('PUBLIC QUEUE SMOKE cancellation:')==1 and
            log.count('Native search original Cancel invoked:')==1 and
            'Native search stale ticket rejected: retired=1 current=2 panelRetained=1' in log,
            'original Cancel/new native search generation missing or duplicated')
    markers=(f'Public search intent: ticket=1 mode={mode} ',
             'Native search original Cancel invoked: ticket=1 ',
             'PUBLIC QUEUE SMOKE cancellation: ticket=1 point=waiting noWorld=1',
             'Native search released: ticket=1 reason=cancel requested status=0',
             'Public intent retired: ticket=1 reason=cancelled nativeIdle=1 disconnect=0',
             'PUBLIC QUEUE SMOKE waiting for retry gate:',
             'PUBLIC QUEUE SMOKE retry gate released:',
             f'Public search intent: ticket=2 mode={mode} ')
    positions=[]
    for marker in markers:
        require(log.count(marker)==1,'missing/duplicate cancel transition: '+marker)
        positions.append(log.index(marker))
    require(positions==sorted(positions),'native Cancel/retry ordering changed')
    require('Client world acquired:' not in log[:positions[-1]] and
            'Public native match joined:' not in log[:positions[-1]] and
            'Public fallback accepted:' not in log,'cancelled ticket acquired a native world')
    starts=re.findall(r'\[(\d+)\] Public search intent: ticket=1 ',log)
    cancels=re.findall(r'\[(\d+)\] PUBLIC QUEUE SMOKE cancellation: ticket=1 ',log)
    require(len(starts)==len(cancels)==1 and 3000<=int(cancels[0])-int(starts[0])<30000,
            'Cancel did not occur during the first waiting interval')
    return dict(passed=True,mode=mode,tickets=[1,2],cancel_elapsed_ms=int(cancels[0])-int(starts[0]),
                no_world_before_retry=True,loadout_preserved=True,physical_input=False)
