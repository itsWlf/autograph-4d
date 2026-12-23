"""Editing a graph. What a node and its wires are: ng_read.py and ng_wires.py.

Every method that the panel calls is one undo step, and one that fails leaves the graph as it was
(G.undo_step). Methods without a step of their own are parts of those; they do not store the data.
"""
import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, INV, keep, make_effect, put, undo_step, value
from ng_log import log
from ng_read import (ADJUST, FOLDER, FX, GraphReader, HIDDEN, INPUT, LAYER, MERGED, OUTPUT, PARENT, PASSIVE, TRANSFORM,
                     inner, is_folder, looking)

TITLES = {MERGED: "Merge", ADJUST: "Adjustment Layer", TRANSFORM: "Transform", OUTPUT: "Graph Out"}


class Graph(GraphReader):

    def step(self, text):
        return undo_step(self.project, text, self.comp)

    def store(self, undo=True):
        """The end of every edit."""
        self.sort_layers(undo)
        G.store(self.comp, self.data, undo)

    def sort_layers(self, undo=True):
        now = [l.getUniqueName() for l in self.comp.getLayers()]
        for to, u in enumerate(self.layer_order()):
            old = now.index(u, to)
            if old != to:
                self.comp.moveLayer(old, to, undo)
                now.insert(to, now.pop(old))

    def place(self, uid, kind, x, y):
        """Make the layer ``uid`` a node. (A name may have been in use before: nothing stays of it.)"""
        self.nodes[uid] = {"k": kind, "x": round(x), "y": round(y)}
        return uid

    def _put_places(self, places):
        for uid, (x, y) in places.items():
            if self.has(uid):
                self.nodes[uid].update(x=round(x), y=round(y))

    # -------------------------------------------------------------- pictures on the upper edge

    def _ready(self, uid):
        """The Param of a node's pictures, put in order before a change."""
        p = self.main(uid)
        if p is None:
            raise GraphError("%s has no input for a picture any more." % self.title(uid))
        W.sweep(p)
        if self.uneven(uid):
            W.spread(p)
        return p

    def _merge_of(self, uid, index):
        """The Merge of a picture, None when it is the only one and has none."""
        pics = self.pictures(uid)
        if not 0 <= index < len(pics):
            raise GraphError("That wire is no longer there.")
        return pics[index][1]

    def _wire(self, src, p):
        p.setGeneratorEffect(W.ref(self.layer(src)), 0, True)

    def add_picture(self, uid, src, at=None, own=False):
        """Lay the picture of ``src`` on the first ``at`` pictures of a node, or on all. Returns its
        Merge, or None when it is the only picture and needs none (``own``: give it one anyway)."""
        p = self._ready(uid)
        if not own and not self.pictures(uid):
            self._wire(src, p)
            return None
        W.spread(p)
        above = self.pictures(uid)[at:] if at is not None else []
        stack = W.Parts(p).stack
        place = W.mods_of(p).getModifierIndex(above[0][1]) if above else stack[-1][0] + 1 if stack else 0
        return W.lay_on(p, self.layer(src), place)

    def drop_picture(self, uid, index):
        """Take a picture off; its blend mode and opacity go with it."""
        p = self._ready(uid)
        m = self._merge_of(uid, index)
        if m is None:
            p.setGeneratorEffect(None, 0, True)
        else:
            W.mods_of(p).removeModifier(keep(m), True)
            W.settle(p)

    def replace_picture(self, uid, index, src):
        """Another node's picture in the same place, with the same blend mode and opacity."""
        p = self._ready(uid)
        m = self._merge_of(uid, index)
        self._wire(src, p if m is None else m.param("foreground"))
        if m is not None:
            G.rename(self.project, m, self.title(src))

    def _move_picture(self, uid, index, to):
        mods = W.mods_of(self._ready(uid))
        to = max(0, min(to, len(self.pictures(uid)) - 1))
        if index != to:
            old, new = (mods.getModifierIndex(self._merge_of(uid, i)) for i in (index, to))
            mods.moveModifier(old, new, True)

    def _put_picture(self, uid, src, at):
        """``src`` as the picture ``at`` of a node; one that it has already changes its place.
        Returns the place above it."""
        there = [s for s, _m in self.pictures(uid)]
        if src in there:
            old = there.index(src)
            at = at - 1 if old < at else at
            self._move_picture(uid, old, at)
        else:
            self.plug(src, uid, str(at))
        return at + 1

    # -------------------------------------------------------------- data on the left edge

    def set_mask(self, uid, src, mode="DestinationIn"):
        """``src`` '' takes the mask off."""
        if self.kind(uid) in (FX, ADJUST):
            self.nodes[uid].pop("mask", None)
            if src:
                self.nodes[uid]["mask"] = src       # for an Adjustment that gets its first modifier later
            for p in self.mask_params(uid):
                if src:
                    self._wire(src, p)
                elif W.linked(p) is not None:
                    p.setGeneratorEffect(None, 0, True)
            return
        q = self.parts(uid)
        if q.mask and src:
            self._wire(src, q.mask[1].param("foreground"))
            put(q.mask[1], "enabled", True)
        elif q.mask:
            q.list.removeModifier(keep(q.mask[1]), True)
        elif src:
            m = make_effect(W.MERGE)
            m.setDisplayName("Mask")
            q.list.insertModifier(m, q.place(len(q.mods)), True)
            m.setUniqueName(W.MASK)
            self._wire(src, m.param("foreground"))
            put(m, "mode", mode)

    def set_parent(self, uid, src):
        """Let a node follow the Transform node ``src``; '' takes it off."""
        mods, i, _old = self.parent(uid)
        if not src:
            if i >= 0:
                mods.removeModifier(keep(mods.getModifierAtIndex(i)), True)
            return
        if i < 0:
            m = make_effect(PARENT)
            mods.addModifier(m, True)
        else:
            m = mods.getModifierAtIndex(i)
        m.param("parent").setDriverParam(self.layer(src).param("transform"), -1, -1, True)

    def add_shared(self, uid, src):
        """A modifier in the node ``uid`` that shares its values with the modifier node ``src``."""
        own = self.own(src)
        if own is None or src in self.shared(uid).values():
            return
        m = make_effect(own.getClassID())
        self.put_modifier(uid, m)
        W.share(own, m)
        self.nodes[uid].setdefault("mods", {})[m.getUniqueName()] = src

    # -------------------------------------------------------------- wires

    def check(self, src, dst, key):
        """Raise when plug() cannot do it. Asked before an undo step is opened, so that what is
        refused leaves the user's redo steps alone."""
        kind, to, data = self.kind(src), self.kind(dst), key == "data"
        if kind == OUTPUT:
            raise GraphError("The Graph Out has nothing to pass on.")
        if to == INPUT or (data and to == OUTPUT):
            raise GraphError("That node has no such input.")
        if to == LAYER and not data and not key.startswith("x:"):
            raise GraphError("A layer has no picture input. Plug into its left side, or lay it over a wire.")
        if data and kind == FX:
            if to == FX:
                raise GraphError("A modifier node holds one modifier. Connect them from top to bottom instead.")
            self._check_maps([m for _i, m in self.user_mods(src)], dst)
            return
        if src == dst or dst in self.upstream(src, data and kind == TRANSFORM):
            raise GraphError("That wire would make a loop.")
        if data and kind != TRANSFORM and to in (FX, ADJUST) and self.user_mods(dst) and not self.mask_params(dst):
            raise GraphError("%s cannot be limited by a mask." % self.title(dst))

    def _check_maps(self, mods, dst):
        """Raise when a modifier cannot go into ``dst``, because another picture that it takes
        (GraphReader.extras()) needs that of ``dst`` itself."""
        for p in (m.param(n) for m in mods for n in W.image_inputs(m)[1]):
            src = self.uid_of(W.linked(p))
            if src and dst in self.upstream(src):
                raise GraphError("That would make a loop: %s needs the picture of this node." % self.title(src))

    def plug(self, src, dst, key):
        """``key``: the place among the pictures ("0", "1"...), "data", or an extra input's key."""
        self.check(src, dst, key)
        if key == "data":
            kind = self.kind(src)
            if kind == TRANSFORM:
                self.set_parent(dst, src)
            elif kind == FX:
                self.add_shared(dst, src)
            else:
                self.set_mask(dst, src)
        elif key.startswith("x:"):
            self._wire(src, self._extra(dst, key))
        else:
            self.add_picture(dst, src, int(key))

    def unplug(self, dst, key):
        """``key`` as read() gives it for a wire."""
        if key.isdigit():
            self.drop_picture(dst, int(key))
        elif key == "transform":
            self.set_parent(dst, "")
        elif key == "mask":
            self.set_mask(dst, "")
        elif key.startswith("mod:"):
            self._take_mod(dst, key[4:])
        else:
            self._extra(dst, key).setGeneratorEffect(None, 0, True)

    def _unplug_all(self, wires):
        """``wires``: [(id, key)]. Pictures from the uppermost down, so that the places below stay. The map of
        a shared modifier that goes is let alone: the modifier node has the same one."""
        going = {(u, k[4:]) for u, k in wires if k.startswith("mod:")}
        for u, k in sorted(wires, key=lambda w: -int(w[1]) if w[1].isdigit() else 1):
            if not (k.startswith("x:") and (u, k[2:].rpartition(":")[0]) in going):
                self.unplug(u, k)

    def _extra(self, uid, key):
        for k, _label, p in self.extras(uid):
            if k == key:
                return p
        raise GraphError("That input is no longer there.")

    def connect(self, srcs, dsts, key):
        """Wire every node of ``srcs`` to every one of ``dsts`` in the given order. ``key`` as for
        plug(); pictures go beside each other from that place on, or on top with ''. Returns why
        some could not be wired; raises when none could."""
        return self.connect_through([(srcs, dsts, key)])

    def connect_through(self, legs):
        """Several connect()s, [(srcs, dsts, key)], one after the other as one undo step: a wire that
        was pulled through a row of nodes."""
        done, refused = 0, []
        self._check_any([(src, dst, key or "0") for srcs, dsts, key in legs for dst in dsts for src in srcs])
        with self.step("Connect Nodes"):
            for srcs, dsts, key in legs:
                for dst in dsts:
                    at = int(key) if key.isdigit() else len(self.pictures(dst))
                    for src in srcs:
                        try:
                            if key == "" or key.isdigit():
                                at = self._put_picture(dst, src, at)
                            else:
                                self.plug(src, dst, key)
                            done += 1
                        except GraphError as e:
                            refused.append((src, dst, str(e)))
            if refused and not done:
                raise GraphError(refused[0][2])
            self.store()
        return ["%s to %s: %s" % (self.title(src), self.title(dst), e) for src, dst, e in refused]

    def _check_any(self, wires):
        """Raise when none of the wires, [(src, dst, key)], is possible."""
        first = None
        for src, dst, key in wires:
            try:
                return self.check(src, dst, key)
            except GraphError as e:
                first = first or e
        if first is not None:
            raise first

    def disconnect(self, dst, key):
        with self.step("Disconnect Nodes"):
            self.unplug(dst, key)
            self.store()

    def rewire(self, src, old_dst, old_key, dst, key):
        """Take the end of a wire somewhere else. Within the pictures of one node that changes their
        order; the picture keeps its blend mode and opacity."""
        same = dst == old_dst
        if same and key == "data" and not old_key.isdigit() and not old_key.startswith("x:"):
            return
        self.check(src, dst, key)
        with self.step("Connect Nodes"):
            if not (same and old_key.isdigit() and key.isdigit()):
                self.unplug(old_dst, old_key)
            if key.isdigit():
                self._put_picture(dst, src, int(key))
            else:
                self.plug(src, dst, key)
            self.store()

    # -------------------------------------------------------------- adding nodes

    def usable(self, uid):
        """``uid`` when a new node can go behind it, else ''."""
        return uid if uid and self.has(uid) and self.kind(uid) not in (OUTPUT, HIDDEN) else ""

    def put_behind(self, uid, after):
        """The new node ``uid``, which has the picture of ``after``, gives it to whatever had it."""
        pics, others = self.readers(after)
        for u, i in pics:
            if u != uid:
                self.replace_picture(u, i, uid)
        if self.kind(uid) not in (FX, TRANSFORM):       # on a left side those are no masks
            for u, k in others:
                if k == "mask" and u != uid:
                    self.set_mask(u, uid)
        self.make_room(uid)

    @looking
    def make_room(self, uid):
        """Move what comes after a node down when it is not clear of it."""
        feeds = {u: {s for _k, s in self.feeds(u)} for u in self.ids()}
        after, todo = set(), [uid]
        while todo:
            u = todo.pop()
            new = [r for r, s in feeds.items() if u in s and r != uid and r not in after]
            after.update(new)
            todo += new
        short = self.nodes[uid]["y"] + G.STEP - min((self.nodes[u]["y"] for u in after), default=self.nodes[uid]["y"] + G.STEP)
        if short > 0:
            for u in after:
                self.nodes[u]["y"] += short

    def add_modifier_node(self, class_id, x, y, after=""):
        after = self.usable(after)
        m = make_effect(class_id)
        with self.step("Add " + m.getDisplayName()):
            uid = self._modifier_node(m, x, y, after)
            self.store()
        return uid

    def _modifier_node(self, m, x, y, after=""):
        l = W.new_layer(self.comp, m.getDisplayName())
        uid = self.place(l.getUniqueName(), FX, x, y)
        if after:
            self._wire(after, l.param("source"))
        W.mods_of(l.param("source")).addModifier(m, True)
        if after:
            self.put_behind(uid, after)
        return uid

    def add_utility(self, kind, x, y, after=()):
        """A Merge, Adjustment, Transform or Graph Out. Behind one node it goes into its wires; it
        takes the pictures of several as they are."""
        after = [u for u in after if self.usable(u)]
        with self.step("Add " + TITLES[kind]):
            uid = self.place(W.new_layer(self.comp, TITLES[kind]).getUniqueName(), kind, x, y)
            for u in after:
                self.add_picture(uid, u)
            if len(after) == 1 and kind != OUTPUT:
                self.put_behind(uid, after[0])
            if self.of_kind(OUTPUT) == [uid]:
                self.show_out(uid)
            self.store()
        return uid

    def add_source(self, what, x, y):
        """A new layer: an image generator, or "item:<unique name>" for a project item."""
        gen, name = self._generator(what)
        with self.step("Add " + name):
            l = W.new_layer(self.comp, name)
            l.param("source").setGeneratorEffect(gen, 0, True)
            uid = self.place(l.getUniqueName(), LAYER, x, y)
            self.store()
        return uid

    def _generator(self, what):
        """(generator or project item, its name) for what add_source() is asked for."""
        if not what.startswith("item:"):
            g = make_effect(what)
            return g, g.getDisplayName()
        item = self.project.getItemByName(what[5:])
        if item is None:
            raise GraphError("That source is no longer in the project.")
        e, me = item.getMainEffectInstance(), self.comp.getProjectItem().getUniqueName()
        if G.is_comp(e) and (item.getUniqueName() == me or G.uses(e, me)):
            raise GraphError("%s shows this graph, so the graph cannot show it." % item.getDisplayName())
        return item, item.getDisplayName()

    def set_generator(self, uids, what):
        """Another generator or source for layers. Their transform and modifiers stay."""
        with self.step("Change Source"):
            for u in uids:
                if self.kind(u) == LAYER:
                    gen, name = self._generator(what)
                    p = self.layer(u).param("source")
                    keep(p.getGeneratorEffect(0))
                    p.setGeneratorEffect(gen, 0, True)
                    G.rename(self.project, self.layer(u), name)

    # -------------------------------------------------------------- into a wire, and out of the graph

    def _let_go(self, uids):
        """Take the pictures of the nodes ``uids`` off every other node, which gets what came into
        them instead. Returns [(id, key)] of the other inputs that they are in, still wired."""
        others = []
        for uid in uids:
            feed = self.way_in(uid, uids)[1]
            pics, rest = self.readers(uid)
            others += [(u, k) for u, k in rest if u not in uids]
            for u, i in sorted(pics, key=lambda r: -r[1]):      # from the top, so that the places below stay
                if u in uids:
                    continue
                if feed and feed not in [s for s, _m in self.pictures(u)]:
                    self.replace_picture(u, i, feed)
                else:
                    self.drop_picture(u, i)
        return others

    def take_out(self, uids, places=None):
        """Free nodes of every wire but those between them. What came in goes on to what they fed,
        as when they are deleted. ``places``: {id: (x, y)}."""
        with self.step("Disconnect Nodes"):
            self._put_places(places or {})
            self._unplug_all(self._let_go(uids))
            self._unplug_all([(u, k) for u, k, _s in self.border(uids)[0]])
            self.store()

    @looking
    def _ends(self, uids):
        """(top, bottom) of nodes that are wired to each other: the one that a wire from outside
        goes into, and the one that it comes out of. The top is '' when only layers begin them,
        which take no picture."""
        given = {s for u in uids for _k, s in self.wired(u)}
        last = [u for u in uids if u not in given]
        if len(last) != 1:
            raise GraphError("These nodes are not connected to each other, so a wire cannot run through them.")
        return self.way_in(last[0], uids)[0], last[0]

    @looking
    def _loops(self, uids, takers, feed, src, dst):
        """Whether the nodes ``uids`` would make a loop in the wire from ``src`` to ``dst``, once
        they are out of their old place and ``takers`` among them get ``src`` instead of ``feed``."""
        def needs(uid):
            seen, todo = set(), [uid]
            while todo:
                u = todo.pop()
                if u and u not in seen and self.has(u):
                    seen.add(u)
                    passed = u not in uids      # then a picture of the nodes is that of what comes into them
                    todo += [self.way_in(s, uids)[1] if passed and s in uids and k.isdigit() else s for k, s in self.feeds(u)]
            return seen
        others = [s for u in uids for k, s in self.feeds(u) if s not in uids and not (u in takers and s == feed and k.isdigit())]
        behind = {u for u in uids if self.upstream(u) & set(takers)}
        return any(dst in needs(s) for s in others) or bool(needs(src) & behind)

    def insert(self, uids, dst, key, places=None):
        """Take a node, or several that are wired to each other, out of the wires that they pass
        pictures on to, and put them into the one that brings picture ``key`` to ``dst``: it goes
        wherever the picture from outside came into them, and comes out of the bottom one. A layer has no
        input of its own for the picture, so it is laid over it. ``places``: {id: (x, y)}."""
        if any(self.kind(u) in (OUTPUT, HIDDEN) for u in uids):
            raise GraphError("The Graph Out cannot go into a wire.")
        if not key.isdigit():
            raise GraphError("Only a picture's wire takes a node in.")
        self._merge_of(dst, int(key))
        if dst in uids:
            return
        top, bottom = self._ends(uids)
        feed, src = self.way_in(bottom, uids)[1], self.pictures(dst)[int(key)][0]
        if src in uids:
            src = self.way_in(src, uids)[1]     # their own wire, as it runs without them
            if not src:
                raise GraphError("That wire is no longer there.")
        takers = [u for u in uids if feed and feed in [s for s, _m in self.pictures(u)]] or [top] * bool(top)
        if self._loops(uids, takers, feed, src, dst):
            raise GraphError("That would make a loop.")
        with self.step("Insert Nodes" if len(uids) > 1 else "Insert Node"):
            self._put_places(places or {})
            self._let_go(uids)
            at = [s for s, _m in self.pictures(dst)].index(src)
            if not top:
                self._put_picture(dst, bottom, at + 1)
            else:
                if not feed:
                    self.add_picture(top, src)
                for u in takers if feed and src != feed else ():
                    has = [s for s, _m in self.pictures(u)]
                    if src in has:
                        self.drop_picture(u, has.index(src))
                        has.remove(src)
                    self.replace_picture(u, has.index(feed), src)
                self.replace_picture(dst, at, bottom)
                short = self.nodes[src]["y"] + G.STEP - self.nodes[top]["y"]
                if short > 0 and abs(self.nodes[src]["x"] - self.nodes[top]["x"]) < G.LANE:     # below it, not beside it
                    for u in uids:
                        self.nodes[u]["y"] += short
                self.make_room(bottom)
            self.store()

    def removable(self, uids):
        """Those of ``uids`` that can be deleted; raises when there are none."""
        outs = self.of_kind(OUTPUT)
        uids = [u for u in uids if self.has(u) and self.kind(u) not in (HIDDEN, INPUT)]
        if all(o in uids for o in outs):
            uids = [u for u in uids if u != self.out()]
        if not uids:
            raise GraphError("The last Graph Out and the input of a folder cannot be deleted.")
        return uids

    def remove(self, uids):
        """Delete nodes. What a node was fed goes on to whatever it fed."""
        uids = self.removable(uids)
        with self.step("Delete Nodes"):
            self.note_deleted(uids)
            self._unplug_all(self._let_go(uids))
            for uid in uids:
                if self.kind(uid) == LAYER:
                    # other layers may be linked to it, so it only leaves the graph
                    self._unplug_all([(uid, k) for k, _s in self.links(uid) if k.startswith("mod:")])
                    put(self.layer(uid), "visible", False)
                    self.nodes[uid] = {"k": HIDDEN, "x": 0, "y": 0}
                else:
                    self._delete_layer(uid)
            self.show_out(self.out())
            self.store()

    def _delete_layer(self, uid):
        self.comp.removeLayer(keep(self.layer(uid)), True)
        del self.nodes[uid]

    # -------------------------------------------------------------- places, colours, switches

    def move(self, places):
        """``places``: {id: (x, y)}."""
        with self.step("Move Nodes"):
            self._put_places(places)
            self.store()

    def set_color(self, uids, color):
        """``color``: "#rrggbb", or '' for the usual one."""
        with self.step("Node Color"):
            for u in uids:
                if color:
                    self.nodes[u]["color"] = color
                else:
                    self.nodes[u].pop("color", None)
            self.store()

    def _apply_solo(self, solo, undo=True):
        """The soloed nodes' layers are the only visible ones; without any, the Graph Out is."""
        out = self.out()
        for u in self.ids():
            on = u in solo if solo else u == out
            if self.visible(u) != on:
                put(self.layer(u), "visible", on, undo)

    def set_solo(self, uids, on):
        with self.step("Solo"):
            uids = {u for u in uids if self.kind(u) != OUTPUT}
            now = set(self.soloed())
            self._apply_solo(now | uids if on else now - uids)

    def show_out(self, uid, undo=True):
        self.data["out"] = uid
        self._apply_solo(self.soloed(), undo)

    def choose_out(self, uid):
        if self.kind(uid) == OUTPUT:
            with self.step("Choose Graph Out"):
                self.show_out(uid)
                self.store()

    def set_fx(self, uids, on):
        """All modifiers of nodes off, or back on as they were."""
        with self.step("Switch Modifiers"):
            for u in uids:
                self._switch_mods(u, on)
            self.store()

    def _switch_mods(self, uid, on):
        """All modifiers of a node off, or on again: those that were on before. ``fx`` in the data
        remembers them."""
        e, mods = self.nodes[uid], {m.getUniqueName(): m for _i, m in self.user_mods(uid)}
        on_now = [n for n, m in mods.items() if value(m, "enabled", True)]
        known = [n for n in e.get("fx", ()) if n in mods]
        if on:
            e.pop("fx", None)
            wanted = known or on_now or list(mods)
        else:
            wanted = []
            if on_now:
                e["fx"] = known + [n for n in on_now if n not in known]
        for n, m in mods.items():
            if (n in on_now) != (n in wanted):
                put(m, "enabled", n in wanted)

    def switch_modifiers(self, tags, on):
        """Single modifiers off or on."""
        with self.step("Switch Modifiers" if len(tags) > 1 else "Switch Modifier"):
            for u, n in tags:
                put(self.mod(u, n), "enabled", on)
                if not on and n in self.nodes[u].get("fx", ()):
                    self.nodes[u]["fx"].remove(n)       # not on again with all the others
            self.store()

    def set_visible(self, uids, on):
        with self.step("Show" if on else "Hide"):
            for u in uids:
                kind = self.kind(u)
                if kind == TRANSFORM:
                    self._switch_transform(u, on)
                elif kind in PASSIVE:
                    self._switch_mods(u, on)
                elif kind != OUTPUT and self.hidden(u) == on:
                    self._set_hidden(u, not on)
            self.store()

    def _switch_transform(self, uid, on):
        whole = self.layer(uid).param("transform")
        if (whole.getDriverParam(0) or (None,))[0] is not None:
            raise GraphError("%s follows the one in another graph, so switch it there." % self.title(uid))
        p = whole.param("amount")
        if G.is_animated(p):
            raise GraphError("The Amount of %s is animated, so it cannot be switched." % self.title(uid))
        if self.hidden(uid) == on:
            if not on:
                self.nodes[uid]["amount"] = p.getValues(0.0)[0]
            p.setValue(self.nodes[uid].pop("amount", 1.0) if on else 0.0, INV, 0, True)

    def _set_hidden(self, uid, off):
        q = self.parts(uid)
        if not off:
            q.list.removeModifier(keep(q.hide[1]), True)
            return
        m = make_effect(W.MERGE)
        m.setDisplayName("Hidden")
        q.list.addModifier(m, True)
        m.setUniqueName(W.HIDE)
        m.param("foreground").setGeneratorEffect(W.nothing(), 0, True)
        put(m, "mode", "DestinationIn")

    def set_open(self, uids, on):
        """Show the modifiers on nodes, or only their number."""
        with self.step("Show Modifiers"):
            for u in uids:
                if self._takes_mods(u):
                    self.nodes[u]["open"] = bool(on)
            self.store()

    # -------------------------------------------------------------- the modifiers on a node

    def _takes_mods(self, uid):
        return self.kind(uid) not in (FX, OUTPUT, HIDDEN)

    def put_modifier(self, uid, m, at=None, keep_mask=False):
        """Put a loose modifier among those of a node. The mask that it has from a node goes, unless it
        was on this one before (``keep_mask``)."""
        q = self.parts(uid)
        src = self.mask(uid) if self.kind(uid) == ADJUST else ""
        q.list.insertModifier(m, q.place(len(q.mods) if at is None else max(0, min(at, len(q.mods)))), True)
        self.nodes[uid].get("mods", {}).pop(m.getUniqueName(), None)        # of one that had the name before
        if W.image_inputs(m)[0]:
            if src:
                self._wire(src, m.param("mask"))
            elif W.linked(m.param("mask")) is not None and not keep_mask:
                m.param("mask").setGeneratorEffect(None, 0, True)

    def _take_mod(self, uid, name):
        """Take a modifier off a node. Returns (the modifier, the modifier node that it is shared
        with or '')."""
        m = keep(self.mod(uid, name))
        self.parts(uid).list.removeModifier(m, True)
        return m, self.nodes[uid].get("mods", {}).pop(name, "")

    def add_modifier(self, uids, class_id):
        uids = [u for u in uids if self._takes_mods(u)]
        if not uids:
            raise GraphError("This node takes no modifiers.")
        with self.step("Add Modifier"):
            for u in uids:
                self.put_modifier(u, make_effect(class_id))
                self.nodes[u]["open"] = True
            self.store()

    # ``tags``: [(id of the node, name of the modifier)], in the order in which they go to their place.

    def move_modifiers(self, tags, dst, at, copy=False):
        """Put modifiers, or copies of them, behind the first ``at`` of a node: another order, or
        another node. Returns their tags there."""
        if not self._takes_mods(dst):
            raise GraphError("That node takes no modifiers.")
        self._check_maps([self.mod(u, n) for u, n in tags], dst)
        there = [(dst, m.getUniqueName()) for _i, m in self.user_mods(dst)]
        if not copy:
            stay = [t for t in there if t not in tags]
            at -= sum(t in tags for t in there[:at])
            if stay[:at] + tags + stay[at:] == there:
                return tags
        with self.step("Duplicate Modifiers" if copy else "Move Modifiers"):
            new = []
            loose = [(keep(W.copy_of(self.mod(u, n))), "") if copy else self._take_mod(u, n) for u, n in tags]
            for (u, _n), (m, src) in zip(tags, loose):
                self.put_modifier(dst, m, at + len(new), u == dst)
                new.append((dst, m.getUniqueName()))
                if src:
                    self.nodes[dst].setdefault("mods", {})[m.getUniqueName()] = src
            self.nodes[dst]["open"] = True
            self.store()
        return new

    def pull_modifiers(self, tags, x, y, copy=False):
        """Take modifiers, or copies of them, off their nodes and make nodes of them. Those of one node
        stand below each other and are wired in their order. Returns the ids."""
        with self.step("Duplicate Modifiers" if copy else "Modifiers to Nodes"):
            mods = []
            for u, n in tags:
                # a shared one leaves a copy: unsharing cannot be undone
                new = keep(W.copy_of(self.mod(u, n))) if copy or n in self.shared(u) else None
                old = self._take_mod(u, n)[0] if not copy else None
                mods.append(old if new is None else new)
            new = self._chains([u for u, _n in tags], mods, x, y)
            self.store()
        return new

    def _chains(self, hosts, mods, x, y):
        """A node for each of the loose modifiers ``mods``, below each other for those that have the
        same one of ``hosts``."""
        new, columns = [], {}
        for host, m in zip(hosts, mods):
            if W.image_inputs(m)[0] and W.linked(m.param("mask")) is not None:
                m.param("mask").setGeneratorEffect(None, 0, True)
            column = columns.setdefault(host, [])
            lane = list(columns).index(host)
            uid = self._modifier_node(m, x + lane * G.LANE, y + len(column) * G.STEP, column[-1] if column else "")
            column.append(uid)
            new.append(uid)
        return new

    def copy_modifiers(self, tags):
        """What paste_modifiers() needs."""
        return [(u, keep(W.copy_of(self.mod(u, n)))) for u, n in tags]

    def paste_modifiers(self, clip, uids, x, y):
        """Put copied modifiers to the end of each of the nodes ``uids``, or make nodes of them when
        there are none. Returns (their tags, the ids of new nodes)."""
        uids = [u for u in uids if self._takes_mods(u)]
        for u in uids:
            self._check_maps([m for _host, m in clip], u)
        with self.step("Paste Modifiers"):
            def again():
                mods = [keep(W.copy_of(m)) for _host, m in clip]
                for p in (m.param(n) for m in mods for n in W.image_inputs(m)[1]):
                    if W.is_wire(p.getGeneratorEffect(0)) and not self.uid_of(W.linked(p)):
                        p.setGeneratorEffect(None, 0, False)        # a map that this graph does not have
                return mods
            tags, new = [], []
            for u in uids:
                for m in again():
                    self.put_modifier(u, m)
                    tags.append((u, m.getUniqueName()))
                self.nodes[u]["open"] = True
            if not uids:
                new = self._chains([host for host, _m in clip], again(), x, y)
            self.store()
        return tags, new

    def absorb(self, uid, dst, at=None):
        """Put the modifier of a modifier node into another node; the modifier node goes."""
        if self.kind(uid) != FX or not self._takes_mods(dst):
            raise GraphError("That node takes no modifiers.")
        if self.readers(uid)[1]:
            raise GraphError("Other nodes use this modifier through its right side. Disconnect them first.")
        self._check_maps([m for _i, m in self.user_mods(uid)], dst)
        with self.step("Node to Modifier"):
            self._let_go([uid])
            # usually one, but the user can give it more in the Inspector
            mods = [self._take_mod(uid, name)[0] for name in [m.getUniqueName() for _i, m in self.user_mods(uid)]]
            self._delete_layer(uid)
            for n, m in enumerate(mods):
                self.put_modifier(dst, m, None if at is None else at + n)
            self.nodes[dst]["open"] = True
            self.store()

    def remove_modifiers(self, tags):
        with self.step("Delete Modifiers" if len(tags) > 1 else "Delete Modifier"):
            for u, n in tags:
                self._take_mod(u, n)
            self.store()

    # -------------------------------------------------------------- changes from outside

    def heal(self):
        """Take in what was changed outside the panel (ails() tells whether there is anything): new
        layers become nodes, another Graph Out takes over for a deleted one, and wires of deleted
        layers are cut until the layers are back. Not undo steps: they would lie on top of the
        user's own, and come again after each undo."""
        W.revive(self.comp)
        left = min((e["x"] for u, e in self.nodes.items() if self.kind(u) != HIDDEN), default=0)
        for n, l in enumerate(self.strangers()):
            self.place(l.getUniqueName(), self._kind_of(l), left - G.LANE * (n + 1), 0)
            put(l, "visible", False, False)
        for u in self.ids():
            try:
                self._heal_node(u)
            except Exception as e:      # one node that cannot be put right does not keep the others as they are
                log("heal: %s is left as it is: %s: %s" % (u, type(e).__name__, e))
        if self.of_kind(OUTPUT):
            self.show_out(self.out(), False)
        self.store(False)

    def _heal_node(self, u):
        self.nodes[u]["k"] = self.right_kind(u)     # (ng_folder.heal() gives a folder node its feed)
        if self.uneven(u):
            W.spread(self.main(u), False)
        for p, m, empty in self.dead(u):
            W.cut(self.comp, p, m, empty)
        for m, own in self.parted(u):
            W.share(own, m, False)

    @staticmethod
    def _kind_of(layer):
        """The kind of node for a layer that was made in the Timeline, as a copy of one for
        example."""
        comp = inner(layer)
        if comp is not None and is_folder(comp):
            return FOLDER
        q = W.Parts(layer.param("source"))
        if not q.direct and not q.stack:
            return LAYER
        return {0: MERGED, 1: FX}.get(len(q.mods), ADJUST)
