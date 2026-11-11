exec(open(__file__.replace("test_transfer.py", "test_safety.py")).read().split('print("== raw access")')[0])
"""transfer_history: copying a card's review history and schedule onto another card must keep history, FSRS,
sync and undo intact. Uses the real Anki library and, for the sync part, Anki's own sync server."""
import contextlib, socket, subprocess, time as _time
from anki.cards_pb2 import FsrsMemoryState

col.set_config("fsrs", True)
os.makedirs(os.path.join(tmp, "backups"), exist_ok=True)
DAY = 86_400_000
NOW = int(_time.time() * 1000)
transfer = sys.modules["claude_anki_mcp.transfer"]


def mk(front, deck=1):
    n = col.new_note(col.models.by_name("Basic")); n["Front"] = front; col.add_note(n, deck); return n.cards()[0].id


def studied(front, deck=1, forget=False, base=0):
    """A card with a realistic history: learning steps, reviews, a lapse and relearning, a manual set-due-date
    entry and optionally a 'forget'. Card fields and FSRS memory are set the way Anki would leave them."""
    cid = mk(front, deck)
    t0 = NOW - 90 * DAY + base
    rows = [(0, 3, -600, 0, 0, 0), (600_000, 3, 1, -600, 0, 0), (1 * DAY, 3, 3, 1, 2500, 1),
            (4 * DAY, 3, 9, 3, 2500, 1), (13 * DAY, 1, -600, 9, 2300, 1), (13 * DAY + 600_000, 3, 1, -600, 2300, 2),
            (14 * DAY, 3, 4, 1, 2300, 1), (16 * DAY, 0, 10, 4, 2300, 4)]   # last: manual set due date
    if forget:
        rows += [(20 * DAY, 0, 0, 0, 0, 4), (20 * DAY + 1000, 3, -600, 0, 0, 0), (20 * DAY + 601_000, 3, 1, -600, 0, 0)]
    rows += [(30 * DAY, 4, 21, 10, 2450, 1), (51 * DAY, 3, 40, 21, 2450, 1)]
    for off, ease, ivl, last, fac, typ in rows:
        col.db.execute("insert into revlog values (?,?,?,?,?,?,?,?,?)", t0 + off, cid, -1, ease, ivl, last, fac, 7000, typ)
    c = col.get_card(cid)
    c.type = c.queue = 2; c.ivl = 40; c.due = col.sched.today - 39 + 40; c.factor = 2450
    c.reps = len([r for r in rows if r[1]]); c.lapses = 1
    c.last_review_time = (t0 + 51 * DAY) // 1000
    col.update_card(c)
    m = col.compute_memory_state(cid)
    c.memory_state = FsrsMemoryState(stability=m.stability, difficulty=m.difficulty)
    c.desired_retention, c.decay = m.desired_retention, m.decay
    col.update_card(c)
    return cid


revlog = lambda cid: [list(r) for r in col.db.all("select * from revlog where cid=? order by id", cid)]
total_revlog = lambda: col.db.scalar("select count() from revlog")
tx = lambda pairs, **kw: call("transfer_history", {"pairs": [{"from_card": a, "to_card": b} for a, b in pairs], **kw})

print("== basic transfer keeps history, schedule and FSRS")
src, dst = studied("source"), mk("target")
src_before, src_card = revlog(src), col.get_card(src)
r = check("transfer works", lambda: tx([(src, dst)]))
got = revlog(dst)
check("every review copied", lambda: len(got) == len(src_before) or 1 / 0)
check("same rating/interval/ease/time/kind, in order",
      lambda: all(g[3:] == s[3:] for g, s in zip(got, src_before)) or 1 / 0)
check("each copy is in the same second as its original (same day for FSRS)",
      lambda: all(g[0] // 1000 == s[0] // 1000 and g[0] != s[0] for g, s in zip(got, src_before)) or 1 / 0)
check("copies are strictly in order", lambda: all(a[0] < b[0] for a, b in zip(got, got[1:])) or 1 / 0)
check("copies are marked to sync (usn -1) and belong to the target", lambda: all(g[2] == -1 and g[1] == dst for g in got) or 1 / 0)
check("source history untouched", lambda: revlog(src) == src_before or 1 / 0)
t, s = col.get_card(dst), col.get_card(src)
for f in ("type", "queue", "due", "ivl", "factor", "reps", "lapses", "left", "last_review_time"):
    check(f"target {f} = source", lambda f=f: getattr(t, f) == getattr(src_card, f) or 1 / 0)
check("source card untouched", lambda: (s.due, s.ivl, s.queue, s.memory_state) == (src_card.due, src_card.ivl, src_card.queue, src_card.memory_state) or 1 / 0)
check("target keeps its own deck", lambda: t.did == 1 or 1 / 0)
m = col.compute_memory_state(dst)
check("target FSRS memory = Anki's FSRS from its history",
      lambda: abs(t.memory_state.stability - m.stability) < 1e-3 and abs(t.memory_state.difficulty - m.difficulty) < 1e-3 or 1 / 0)
check("target FSRS memory = source's (same preset)",
      lambda: abs(t.memory_state.stability - src_card.memory_state.stability) < 1e-3 and abs(t.memory_state.difficulty - src_card.memory_state.difficulty) < 1e-3 or 1 / 0)
check("desired retention and decay set", lambda: t.desired_retention == src_card.desired_retention and t.decay == src_card.decay or 1 / 0)
check("report lists the pair", lambda: r["transferred"][0]["reviews_copied"] == len(src_before) or 1 / 0)
check("undo list left empty (Edit > Undo can't revert half of it)", lambda: col.undo_status().undo == "" or 1 / 0)
check("a backup was made", lambda: os.listdir(os.path.join(tmp, "backups")) or 1 / 0)
msg = col.fix_integrity()[0]
check("Check Database finds nothing to fix", lambda: "last review" not in msg.lower() and "fixed" not in msg.lower() or 1 / 0)
check("memory unchanged after Check Database", lambda: col.get_card(dst).memory_state == t.memory_state or 1 / 0)

print("== the next review treats both cards the same")
call("answer_card", {"card_id": src, "rating": 3}); call("answer_card", {"card_id": dst, "rating": 3})
a1, b1 = col.get_card(src).memory_state, col.get_card(dst).memory_state
check("same stability after the same answer", lambda: abs(a1.stability - b1.stability) < 1e-3 or 1 / 0)
check("same difficulty after the same answer", lambda: abs(a1.difficulty - b1.difficulty) < 1e-3 or 1 / 0)

print("== 'forget' entries in the history are kept (they reset FSRS)")
fs, ft = studied("forgot", forget=True, base=7), mk("forgot target")
check("transfer with a forget entry", lambda: tx([(fs, ft)]))
check("forget entry copied", lambda: [g[3:] for g in revlog(ft)] == [x[3:] for x in revlog(fs)] or 1 / 0)
check("FSRS memory matches source", lambda: abs(col.get_card(ft).memory_state.stability - col.get_card(fs).memory_state.stability) < 1e-3 or 1 / 0)

print("== target in a deck with different FSRS parameters")
p2 = col.decks.add_config_returning_id("Other params")
conf = col.decks.get_config(p2)
conf["fsrsParams6"] = [0.5, 2.5, 4.6, 16.0, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614,
                       0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542]
col.decks.update_config(conf)
d2 = col.decks.id("Other"); dk = col.decks.get(d2); dk["conf"] = p2; col.decks.save(dk)
ps, pt = studied("preset src", base=11), mk("preset target", deck=d2)
check("transfer across presets", lambda: tx([(ps, pt)]))
pm, pc = col.compute_memory_state(pt), col.get_card(pt)
check("target memory follows its own preset (what Anki would recompute)",
      lambda: abs(pc.memory_state.stability - pm.stability) < 1e-3 or 1 / 0)
check("...which differs from the source's", lambda: abs(pc.memory_state.stability - col.get_card(ps).memory_state.stability) > 1e-3 or 1 / 0)
check("schedule still copied", lambda: (pc.due, pc.ivl) == (col.get_card(ps).due, col.get_card(ps).ivl) or 1 / 0)

print("== learning cards, suspended targets, source_after")
ls_ = mk("learning src")
col.db.execute("insert into revlog values (?,?,?,?,?,?,?,?,?)", NOW - 60_000, ls_, -1, 3, -600, 0, 0, 5000, 0)
c = col.get_card(ls_); c.type = c.queue = 1; c.due = int(_time.time()) + 540; c.left = 1001; col.update_card(c)
lt = mk("learning target"); col.sched.suspend_cards([lt])
check("learning card transfer", lambda: tx([(ls_, lt)], source_after="suspend"))
c, ct = col.get_card(ls_), col.get_card(lt)
check("learning due (a time, not a day) copied", lambda: ct.due == c.due and ct.left == 1001 and ct.type == 1 or 1 / 0)
check("suspended target stays suspended", lambda: ct.queue == -1 or 1 / 0)
check("source suspended when asked", lambda: c.queue == -1 or 1 / 0)
ss, st_ = studied("suspended src", base=13), mk("unsuspended target")
col.sched.suspend_cards([ss])
check("suspended source", lambda: tx([(ss, st_)]))
check("target gets the real queue, not 'suspended'", lambda: col.get_card(st_).queue == 2 or 1 / 0)

print("== refusals change nothing")
a, b, c3 = studied("r1", base=17), mk("r2"), studied("r3", base=19)
n0 = total_revlog()
check("target with history refused", lambda: tx([(a, c3)]), "already has review history")
check("running a transfer twice refused (no duplicate history)", lambda: tx([(src, dst)]), "already has review history")
check("onto itself refused", lambda: tx([(a, a)]), "onto itself")
check("source without history refused", lambda: tx([(b, mk("r4"))]), "no review history")
check("unknown card refused", lambda: tx([(a, 999)]), "not found")
check("card in two pairs refused", lambda: tx([(a, b), (b, mk("r5"))]), "more than one pair")
check("bad pairs refused", lambda: call("transfer_history", {"pairs": [{"from_card": a}]}), "from_card and to_card")
check("empty pairs refused", lambda: call("transfer_history", {"pairs": []}), "non-empty")
check("bad source_after refused", lambda: tx([(a, b)], source_after="delete"), "source_after")
studied_target = mk("studied no log"); c = col.get_card(studied_target); c.type = c.queue = 2; c.reps = 3; col.update_card(c)
check("already-studied target refused", lambda: tx([(a, studied_target)]), "already been studied")
fd = col.decks.new_filtered("Filt"); fdeck = col.decks.get(fd); fdeck["terms"] = [[f"cid:{c3}", 10, 0]]; col.decks.save(fdeck); col.sched.rebuild_filtered_deck(fd)
check("filtered-deck source refused", lambda: tx([(c3, mk("r6"))]), "filtered deck")
col.sched.empty_filtered_deck(fd)
check("one bad pair stops all pairs", lambda: tx([(a, b), (c3, c3)]), "onto itself")
check("nothing written by any refusal", lambda: total_revlog() == n0 and not revlog(b) or 1 / 0)

print("== dry run and asking in Anki")
plan = check("dry run", lambda: tx([(a, b)], dry_run=True))
check("dry run reports the plan", lambda: plan["dry_run"] and plan["pairs"][0]["reviews"] == len(revlog(a)) or 1 / 0)
check("dry run changes nothing", lambda: total_revlog() == n0 and col.get_card(b).type == 0 or 1 / 0)
asked = []
tools.ask_change = lambda app, title, details, undoable: asked.append((title, details, undoable)) or False
check("user saying no refuses", lambda: tx([(a, b)]), "said no")
check("prompt names the transfer and says it can't be undone",
      lambda: "review history" in asked[0][0] and "can't be undone" in asked[0][1] and asked[0][2] is False or 1 / 0)
check("nothing changed after no", lambda: total_revlog() == n0 and col.get_card(b).type == 0 or 1 / 0)
asked.clear()
check("invalid pair refused before asking", lambda: tx([(a, a)]), "onto itself")
check("...without a prompt", lambda: not asked or 1 / 0)
tools.ask_change = lambda *x: True

print("== failure part-way puts everything back")
orig_update = col.update_cards
calls = {"n": 0}
def flaky(cards):
    calls["n"] += 1
    if calls["n"] == 2:
        raise RuntimeError("disk full")
    return orig_update(cards)
col.update_cards = flaky
check("failure reported", lambda: tx([(a, b)]), "put back")
col.update_cards = orig_update
check("no history left on the target", lambda: not revlog(b) and total_revlog() == n0 or 1 / 0)
check("target is new again", lambda: col.get_card(b).type == 0 and col.get_card(b).memory_state is None or 1 / 0)
check("and can be transferred afterwards", lambda: tx([(a, b)]))

print("== several pairs; ids that would collide")
pairs = [(studied(f"m{i}", base=23 + i), mk(f"mt{i}")) for i in range(3)]
first = revlog(pairs[0][0])[0][0]
check("fixture: id+1 is already another card's review", lambda: col.db.scalar("select cid from revlog where id=?", first + 1) == pairs[1][0] or 1 / 0)
check("batch of 3", lambda: len(tx(pairs)["transferred"]) == 3 or 1 / 0)
check("collision skipped, still the same second",
      lambda: revlog(pairs[0][1])[0][0] not in (first, first + 1) and revlog(pairs[0][1])[0][0] // 1000 == first // 1000 or 1 / 0)
check("all histories copied", lambda: all([x[3:] for x in revlog(p)] == [x[3:] for x in revlog(q)] for p, q in pairs) or 1 / 0)

print("== restrict_edits")
cfg.update(restrict_edits=True, allowed_edit_tools=["add_tags"])
check("hidden and refused when not allowed", lambda: tx([(a, mk("rx"))]), "not one of the editing tools")
cfg.pop("restrict_edits"); cfg.pop("allowed_edit_tools")

print("== another device gets the history after a normal sync")
def free_port():
    sk = socket.socket(); sk.bind(("127.0.0.1", 0)); p = sk.getsockname()[1]; sk.close(); return p
port = free_port()
env = dict(os.environ, SYNC_USER1="u:p", SYNC_BASE=os.path.join(tmp, "syncbase"), SYNC_HOST="127.0.0.1", SYNC_PORT=str(port))
server_proc = subprocess.Popen([sys.executable, "-m", "anki.syncserver"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        _time.sleep(0.1)
    from anki.sync_pb2 import SyncCollectionResponse as R
    ep = f"http://127.0.0.1:{port}/"
    devA = Collection(os.path.join(tmp, "devA", "collection.anki2")) if os.makedirs(os.path.join(tmp, "devA")) is None else None
    devB = Collection(os.path.join(tmp, "devB", "collection.anki2")) if os.makedirs(os.path.join(tmp, "devB")) is None else None
    auth = devA.sync_login("u", "p", ep)
    def sync(c2):
        res = c2.sync_collection(auth, False)
        if res.required in (R.FULL_SYNC, R.FULL_UPLOAD, R.FULL_DOWNLOAD):
            c2.close_for_full_sync()
            c2.full_upload_or_download(auth=auth, server_usn=res.server_media_usn, upload=res.required != R.FULL_DOWNLOAD)
            c2.reopen(after_full_sync=True)
    main_col = col
    col = devA; mw.col = devA; devA.set_config("fsrs", True)
    ys, yt = studied("sync src"), mk("sync target")
    sync(devA); sync(devB)
    check("transfer on device A", lambda: tx([(ys, yt)]))
    sync(devA); sync(devB)
    check("device B has the copied history", lambda: [list(x)[3:] for x in devB.db.all("select * from revlog where cid=? order by id", yt)]
          == [x[3:] for x in revlog(ys)] or 1 / 0)
    cb = devB.get_card(yt); ca = devA.get_card(yt)
    check("device B has the schedule and FSRS memory", lambda: (cb.due, cb.ivl, cb.reps, cb.memory_state) == (ca.due, ca.ivl, ca.reps, ca.memory_state) or 1 / 0)
    check("device B keeps the source's history too", lambda: devB.db.scalar("select count() from revlog where cid=?", ys) == len(revlog(ys)) or 1 / 0)
    check("no full sync was needed afterwards", lambda: devA.sync_collection(auth, False).required in (R.NO_CHANGES, R.NORMAL_SYNC) or 1 / 0)
    col = main_col; mw.col = main_col
finally:
    server_proc.terminate(); server_proc.wait()

print("== packaging")
import ast as _ast
_pkg = open(os.path.join(ADDON, "scripts", "package.py"), encoding="utf-8").read()
_files = next(_ast.literal_eval(n.value) for n in _ast.walk(_ast.parse(_pkg))
              if isinstance(n, _ast.Assign) and getattr(n.targets[0], "id", "") == "ADDON_FILES")
check("transfer.py is in the .ankiaddon", lambda: "transfer.py" in _files or 1 / 0)
check("every top-level add-on module is packaged",
      lambda: not [f for f in os.listdir(ADDON) if f.endswith(".py") and f not in _files and f != "build.py"] or 1 / 0)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
