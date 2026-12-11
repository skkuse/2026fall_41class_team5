"""Short follow-up context for Ask Campus (FR-F2-12).

Only the previous turn's topic terms are kept, per (user, session), in process memory with a size
bound. No answer text or personal data is stored, and a restart forgets everything.
"""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from .evidence import normalize_query

# Words that ask *about* a topic (when, where, how, documents) without naming one.
_GENERIC_STEMS = (
    "신청",
    "방법",
    "서류",
    "마감",
    "언제",
    "어디",
    "기간",
    "일정",
    "조건",
    "자격",
    "대상",
    "필요",
    "제출",
    "절차",
    "장소",
    "비용",
    "준비",
    "뭐",
    "뭘",
    "무엇",
    # attributes of the previous topic: a course's professor, time, difficulty; a requirement's credits
    "교수",
    "시간",
    "어려",
    "쉬",
    "난이도",
    "후기",
    "강의실",
    "학점",
    "몇",
    "얼마",
)
# Pointing words ("that one", "then") that refer back to the previous turn.
_POINTING = frozenset("그거 그건 그것 그것은 이거 이건 저거 거기 그럼 그러면 그때 그거랑 그리고".split())


def _is_generic(term: str) -> bool:
    return term in _POINTING or term.startswith(_GENERIC_STEMS)


def topic_terms(question: str) -> tuple[str, ...]:
    """Key terms that name what the question is about."""
    terms = [term for term in normalize_query(question).terms if not _is_generic(term)]
    compact = question.replace(" ", "")
    # In the order the student wrote them ("자료구조 수업", not synonym-first "수업 자료구조").
    return tuple(sorted(terms, key=lambda t: compact.find(t) if t in compact else len(compact)))


def is_followup(question: str) -> bool:
    """A question that names no topic of its own ("마감은 언제야?", "그거 어디서 해?")."""
    return not topic_terms(question)


def topic_label(topic: tuple[str, ...]) -> str:
    """Readable topic: drop terms already contained in a longer one (장학금 ⊂ 국가장학금)."""
    return " ".join(t for t in topic if not any(t != other and t in other for other in topic))


def rewrite(question: str, topic: tuple[str, ...]) -> str:
    """Prefix the remembered topic and drop pointing words so retrieval sees a complete question."""
    words = [w for w in question.split() if w.rstrip("?!.,은는이가을를도") not in _POINTING]
    return " ".join([topic_label(topic), *words])


class SessionMemory:
    def __init__(self, max_sessions: int = 1000):
        self.max_sessions = max_sessions
        self._topics: OrderedDict[tuple[str, str], tuple[str, ...]] = OrderedDict()
        # The previous answer's verified deadline and sources (no answer text): "그럼 마감은 언제야?" answers from it.
        self._deadlines: dict[tuple[str, str], tuple[str, tuple]] = {}
        self._lock = Lock()

    def remember_deadline(self, user_id: str, session_id: str, deadline: str | None, sources: tuple) -> None:
        with self._lock:
            key = (user_id, session_id)
            if deadline and sources:
                self._deadlines[key] = (deadline, sources)
            else:
                self._deadlines.pop(key, None)
            while len(self._deadlines) > self.max_sessions:
                self._deadlines.pop(next(iter(self._deadlines)))

    def deadline(self, user_id: str, session_id: str) -> tuple[str, tuple] | None:
        with self._lock:
            return self._deadlines.get((user_id, session_id))

    def __len__(self) -> int:
        return len(self._topics)

    def topic(self, user_id: str, session_id: str) -> tuple[str, ...]:
        with self._lock:
            return self._topics.get((user_id, session_id), ())

    def remember(self, user_id: str, session_id: str, topic: tuple[str, ...]) -> None:
        with self._lock:
            key = (user_id, session_id)
            self._topics[key] = topic
            self._topics.move_to_end(key)
            while len(self._topics) > self.max_sessions:
                self._topics.popitem(last=False)

    def forget(self, user_id: str, session_id: str) -> None:
        with self._lock:
            self._topics.pop((user_id, session_id), None)
            self._deadlines.pop((user_id, session_id), None)

    def clear(self) -> None:
        with self._lock:
            self._topics.clear()
            self._deadlines.clear()


SESSION_MEMORY = SessionMemory()
