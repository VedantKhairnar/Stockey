# Loaded by the dashboard server and (via sitecustomize + PYTHONPATH) by the skill scripts.
# 1. Prefer IPv4: Yahoo's IPv6 addresses are dead on some networks and urllib waits out its whole
#    timeout on each before falling back.
# 2. Cache DNS answers for 5 minutes and retry failed lookups: the macOS resolver intermittently
#    answers "nodename nor servname provided" when many lookups arrive at once. A stale answer
#    beats no answer.
import socket, threading, time
_orig = socket.getaddrinfo
_cache, _lock = {}, threading.Lock()
TTL = 300


def _v4(host, port, family=0, type=0, proto=0, flags=0):
    key = (host, port, family, type, proto, flags)
    now = time.time()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < TTL:
        return hit[1]
    last = None
    for attempt in range(5):
        try:
            res = _orig(host, port, family, type, proto, flags)
            v4 = [r for r in res if r[0] == socket.AF_INET]
            res = v4 or res
            with _lock:
                _cache[key] = (now, res)
            return res
        except socket.gaierror as e:
            last = e
            time.sleep(0.4 * (attempt + 1))
    if hit:                       # lookup keeps failing: reuse the stale answer
        return hit[1]
    raise last


socket.getaddrinfo = _v4
