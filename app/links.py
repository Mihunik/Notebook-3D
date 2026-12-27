"""Связи между проектами: главный проект и его части или просто связанные проекты.

В project.json: "parts" — id проектов, из которых собран этот; "related" — id просто связанных
(пишется в одном из двух, читается в обе стороны). id удалённых проектов не вычищаем:
вернёшь проект из корзины, и связь снова на месте.
"""
from __future__ import annotations

from dataclasses import dataclass

PARTS, OWNER, RELATED = "parts", "owner", "related"


def _ids(p, key) -> list[str]:
    v = p.data.get(key)
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def parts(p, projects) -> list:
    """Из каких проектов собран этот."""
    by_id = {q.id: q for q in projects}
    return [by_id[i] for i in dict.fromkeys(_ids(p, "parts")) if i in by_id and i != p.id]


def owners(p, projects) -> list:
    """В какие большие проекты входит этот."""
    return [q for q in projects if q.id != p.id and p.id in _ids(q, "parts")]


def related(p, projects) -> list:
    mine = _ids(p, "related")
    return [q for q in projects if q.id != p.id and (q.id in mine or p.id in _ids(q, "related"))]


def linked(p, projects) -> list[tuple[str, object]]:
    """Все связи проекта: [(кто он для этого проекта, проект)]."""
    return ([(OWNER, q) for q in owners(p, projects)] + [(PARTS, q) for q in parts(p, projects)]
            + [(RELATED, q) for q in sorted(related(p, projects), key=lambda q: q.name.lower())])


def _drop(p, q) -> bool:
    changed = False
    for key in ("parts", "related"):
        ids = _ids(p, key)
        if q.id in ids:
            p.data[key] = [i for i in ids if i != q.id]
            changed = True
    return changed


def _fresh(*projects):
    for p in projects:
        if p.changed_on_disk():
            p.reload()


def link(p, q, kind: str) -> None:
    """Связать. kind — кем q станет для p: PARTS (часть), OWNER (общий проект), RELATED (просто связан).
    Между двумя проектами одна связь: новая заменяет старую."""
    if p.id == q.id:
        return
    _fresh(p, q)
    if kind == OWNER:
        p, q, kind = q, p, PARTS
    had = q.id in _ids(p, "parts" if kind == PARTS else "related")
    if had and not _ids(q, "parts").count(p.id):
        return
    _drop(p, q)
    _drop(q, p)
    p.data.setdefault("parts" if kind == PARTS else "related", []).append(q.id)
    if kind == PARTS:
        p.log(f"Добавлена часть: «{q.name}»")
        q.log(f"Стал частью проекта «{p.name}»")
    else:
        p.log(f"Связан с проектом «{q.name}»")
        q.log(f"Связан с проектом «{p.name}»")
    p.save()
    q.save()


def unlink(p, q) -> None:
    _fresh(p, q)
    a, b = _drop(p, q), _drop(q, p)
    if a or b:
        p.log(f"Убрана связь с проектом «{q.name}»")
        q.log(f"Убрана связь с проектом «{p.name}»")
        p.save()
        q.save()


@dataclass
class Group:
    main: object | None  # общий проект; None — проекты просто связаны
    others: list

    @property
    def members(self) -> list:
        return ([self.main] if self.main else []) + self.others

    @property
    def title(self) -> str:
        return self.main.name if self.main else " + ".join(p.name for p in self.others)

    @property
    def progress(self) -> float:
        m = self.members
        return sum(p.progress() for p in m) / len(m)

    @property
    def done(self) -> int:
        return sum(1 for p in self.others if p.status == "done")

    @property
    def key(self) -> tuple:
        return (self.main.id if self.main else "", *(p.id for p in self.others))


def groups(projects) -> list[Group]:
    """Большие проекты: каждый общий проект со своими частями и цепочки просто связанных."""
    out = [Group(p, ps) for p in projects if (ps := parts(p, projects))]
    covered = [set(g.key) for g in out]
    seen = set()
    for p in projects:
        if p.id in seen:
            continue
        chain, todo = [], [p]
        while todo:
            q = todo.pop()
            if q.id not in seen:
                seen.add(q.id)
                chain.append(q)
                todo += related(q, projects)
        if len(chain) > 1 and not any({q.id for q in chain} <= c for c in covered):
            out.append(Group(None, sorted(chain, key=lambda q: q.name.lower())))
    return out
