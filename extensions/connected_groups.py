#!/usr/bin/env python3
import inkex

class GroupTouchingObjects(inkex.EffectExtension):
    def add_arguments(self, pars):
        pars.add_argument("--max_gap", type=float, default=0.0)

    def effect(self):
        selected = list(self.svg.selection.values())
        if len(selected) < 2:
            self.svg.selection.clear()
            return

        # Convert the gap from CSS pixels to SVG document units.
        gap = self.svg.unittouu(f"{max(0.0, self.options.max_gap)}px")
        parents = {}

        for el in selected:
            parent = el.getparent()
            if parent is None:
                continue
            try:
                bbox = el.bounding_box()
            except Exception:
                continue
            if bbox is not None:
                parents.setdefault(parent, []).append((el, bbox))

        for parent, items in parents.items():
            n = len(items)
            if n < 2:
                continue

            root = list(range(n))

            def find(i):
                while root[i] != i:
                    root[i] = root[root[i]]
                    i = root[i]
                return i

            def union(a, b):
                a, b = find(a), find(b)
                if a != b:
                    root[b] = a

            for i in range(n):
                a = items[i][1]
                for j in range(i + 1, n):
                    b = items[j][1]
                    separated = (
                        a.right < b.left - gap or
                        b.right < a.left - gap or
                        a.bottom < b.top - gap or
                        b.bottom < a.top - gap
                    )
                    if not separated:
                        union(i, j)

            components = {}
            for i, (el, _) in enumerate(items):
                components.setdefault(find(i), []).append(el)

            groups = [els for els in components.values() if len(els) > 1]

            # Do not wrap all children of an existing group in another group.
            all_children = list(parent)
            selected_elements = [el for el, _ in items]
            if (
                isinstance(parent, inkex.Group)
                and len(groups) == 1
                and len(selected_elements) == len(all_children)
                and set(selected_elements) == set(all_children)
                and len(groups[0]) == len(all_children)
            ):
                continue

            groups.sort(
                key=lambda els: min(parent.index(el) for el in els),
                reverse=True
            )

            for els in groups:
                first = min(parent.index(el) for el in els)
                group = inkex.Group()
                parent.insert(first, group)
                els.sort(key=lambda el: parent.index(el))
                for el in els:
                    group.append(el)

        self.svg.selection.clear()

if __name__ == "__main__":
    GroupTouchingObjects().run()
