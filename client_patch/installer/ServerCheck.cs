using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

// Public RC status only. The unverified RC TLS connection carries a random
// challenge, never an identity, credential, file path or installation request.
internal sealed class ServerCheck {
    internal readonly string State, Version;
    internal readonly int Ping;
    internal readonly int Players, Matches;
    internal ServerCheck(string state, string version = "", int ping = -1)
        : this(state, version, ping, -1, -1) {}
    internal ServerCheck(string state, string version, int ping, int players, int matches) {
        State = state; Version = version; Ping = ping; Players = players; Matches = matches;
    }
    internal string Activity {
        get {
            if (State != "Online") return "";
            string players = Players > 0 ? Players + (Players == 1 ? " player" : " players") : "";
            string matches = Matches > 0 ? Matches + (Matches == 1 ? " active match" : " active matches") : "";
            return players + (players.Length > 0 && matches.Length > 0 ? "   \u00b7   " : "") + matches;
        }
    }
    internal static string Normalize(string text) {
        var host = text.Trim();
        if (host.Length == 0 || host.Length > 253) return null;
        IPAddress ip;
        if (IPAddress.TryParse(host, out ip) && host.IndexOf('%') < 0) return ip.ToString();
        try { host = new IdnMapping().GetAscii(host); }
        catch (ArgumentException) { return null; }
        if (host.EndsWith(".", StringComparison.Ordinal)) host = host.Substring(0, host.Length - 1);
        if (host.Length > 253) return null;
        foreach (var label in host.Split('.'))
            if (!Regex.IsMatch(label, @"\A[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\z")) return null;
        return host;
    }

    static byte[] Read(Stream stream, int length) {
        byte[] bytes = new byte[length];
        for (int n = 0; n < length;) {
            int read = stream.Read(bytes, n, length - n);
            if (read == 0) throw new EndOfStreamException();
            n += read;
        }
        return bytes;
    }

    static TcpClient Connect(string host, int port, CancellationToken stop) {
        IPAddress literal;
        var targets = IPAddress.TryParse(host, out literal) ? new [] {literal} : Dns.GetHostAddresses(host);
        // .NET Framework's IPv6 TcpClient can skip IPv4 answers for a DNS name.
        // Match each socket to its endpoint, sharing one deadline across attempts.
        foreach (var family in new [] {AddressFamily.InterNetwork, AddressFamily.InterNetworkV6}) {
            foreach (var ip in targets) {
                if (family != ip.AddressFamily) continue;
                stop.ThrowIfCancellationRequested();
                var client = new TcpClient(family);
                try {
                    using (stop.Register(client.Close)) client.Connect(ip, port);
                    return client;
                } catch (SocketException) { client.Close(); }
                catch { client.Close(); throw; }
            }
        }
        throw new IOException("No reachable endpoint");
    }

    internal static ServerCheck Probe(string host, int port, CancellationToken stop) {
        var result = Query(host, port, stop, 2);
        // Only the fixed legacy rejection warrants a second connection.
        return result.State == "Reachable" ? Query(host, port, stop, 1) : result;
    }

    static ServerCheck Query(string host, int port, CancellationToken stop, byte revision) {
        try {
            using (var client = Connect(host, port, stop))
            using (stop.Register(client.Close)) {
                stop.ThrowIfCancellationRequested();
                client.NoDelay = true;
                client.ReceiveTimeout = client.SendTimeout = 4000;
                using (var stream = new SslStream(client.GetStream(), false, delegate { return true; })) {
                    stream.AuthenticateAsClient(host, null, SslProtocols.Tls12, false);
                    // Little-endian body size, status opcode, BAR revision and eight random bytes.
                    byte[] query = {13,0,0,0,78,66,65,82,revision,0,0,0,0,0,0,0,0};
                    byte[] nonce = new byte[8];
                    using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(nonce);
                    Buffer.BlockCopy(nonce, 0, query, 9, 8);
                    var clock = Stopwatch.StartNew();
                    stream.Write(query, 0, query.Length);
                    int size = BitConverter.ToInt32(Read(stream, 4), 0);
                    int versionOffset = revision == 2 ? 21 : 13;
                    if (size < 14 || size > versionOffset + 64) return new ServerCheck("Unavailable");
                    var response = Read(stream, size);
                    int ping = Math.Max(1, (int)Math.Round(clock.Elapsed.TotalMilliseconds));
                    // Older RC servers return their fixed protocol rejection to unknown preludes.
                    if (response[0] == 255 && Encoding.ASCII.GetString(response, 1, size-1) == "authentication failed")
                        return new ServerCheck("Reachable", "", ping);
                    if (response[0] != 79 || size <= versionOffset) return new ServerCheck("Unavailable");
                    for (int i = 1; i <= 12; i++) if (response[i] != query[i+4]) return new ServerCheck("Unavailable");
                    string version = Encoding.ASCII.GetString(response, versionOffset, size-versionOffset);
                    if (!Regex.IsMatch(version, @"\A[A-Za-z0-9][A-Za-z0-9.+-]{0,63}\z")) return new ServerCheck("Unavailable");
                    if (revision == 1) return new ServerCheck("Online", version, ping);
                    int players = BitConverter.ToInt32(response, 13), matches = BitConverter.ToInt32(response, 17);
                    if (players < 0 || matches < 0) return new ServerCheck("Unavailable");
                    return new ServerCheck("Online", version, ping, players, matches);
                }
            }
        } catch (Exception error) {
            if (!(error is SocketException || error is IOException || error is ObjectDisposedException ||
                  error is AuthenticationException || error is InvalidOperationException || error is ArgumentException)) throw;
            return new ServerCheck("Unreachable");
        }
    }
}
