from gateway_des import *
import multiprocessing as mp
B = P(); L2 = ("lifeline", "fcfs"); L3 = ("lifeline", "identity", "fcfs")
PARTS = {
 "load": [(f"{x}", replace(B, load=x), ALL) for x in (.8, .9, 1.0, 1.2, 1.5, 2.0, 3.0)],
 "respond": [(f"{x}", replace(B, respond=x), L3) for x in (0, .2, .4, .6, .8, 1)],
 "silent": [(f"{x}", replace(B, respond_everyday=x), L2) for x in (0, .2, .4, .6, .8, 1)],
 "share": [(f"{x}", replace(B, danger=x), L2 + ("oracle",)) for x in (.02, .05, .1, .2, .4, .6)],
 "emergency": [(f"{x}", replace(B, emergency=x), L3) for x in (0, .25, .5, .75, .9, 1)],
 "lie": [(f"{x}", replace(B, lie=x), L2) for x in (0, .02, .05, .1, .2, .4)],
 "delay": [(f"{x}", replace(B, delay=x), L2) for x in (5, 15, 25, 60, 120, 300)],
 "channels": [(f"{x}", replace(B, channels=x), L2 + ("redial",)) for x in (5, 10, 20, 60, 120)],
 "patience": [(f"{x}", replace(B, patience=x), L2 + ("redial",)) for x in (300, 600, 1200, 2400)],
 "errors": [(f"{s}|{f}", replace(B, respond=1, words=1, sens=s, false_alarm=f), ("lifeline",)) for s in (.5, .6, .7, .8, .9, 1) for f in (0, .02, .05, .1, .2, .3)],
}
def job(a): part, k, p, pol, n = a; return part, k, study(p, pol, n)
if __name__ == "__main__":
    n = int(sys.argv[1]); parts = sys.argv[2:] or list(PARTS)
    jobs = [(q, k, p, pol, max(20, n // 2) if q == "errors" else n) for q in parts for k, p, pol in PARTS[q]]
    out = {q: {} for q in parts}
    with mp.Pool(6) as pool:
        for q, k, r in pool.imap_unordered(job, jobs): out[q][k] = r
    for q in parts: save("e3_" + q, {k: out[q][k] for k, *_ in PARTS[q]})
