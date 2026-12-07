#!/usr/bin/env python3
"""
hookscore.py - score the first line of a Reel on the five things strong hooks
have in common, and rank a batch of them against each other.

What this is:  five local heuristics, computed on your machine from the text
alone. They measure properties that hooks which hold attention tend to share -
a length you can say in under three seconds, a concrete marker, something at stake,
the payload at the front rather than the back, and a viewer to aim it at.

What this is NOT:  a view predictor. It was tested against 74 real short-form
hooks, transcribed from the first three seconds of the top eight and bottom
eight performers on five channels. Separating a real hook from a deliberately
bad one it does well: AUC 0.83, and 9 of 10 written-to-be-bad hooks scored
below the real median. Separating a good creator's hits from that same
creator's misses it barely does at all: AUC 0.56, where 0.50 is a coin flip.

So use it for what it measured well. It catches greetings, preambles, hooks
with nothing concrete in them and hooks that take five seconds to say. It will
not tell you which of two decent hooks will travel, and nothing that reads text
can, because that is decided by your face, your edit, your audio and who
Instagram shows it to. Trust the retention graph over this script.

Each check returns 0 to 100. Higher is better.

Usage
  python3 hookscore.py hooks.txt              # one hook per line, ranked
  python3 hookscore.py --hook "I lost $18,000 on one missing contract."
  pbpaste | python3 hookscore.py -
  python3 hookscore.py hooks.txt --json
"""

import argparse
import json
import re
import statistics
import sys

WORD_RE = re.compile(r"[A-Za-z0-9$%'’\-가-힣]+")
HANGUL_RE = re.compile(r"[가-힣]")
MBTI_RE = re.compile(r"(?<![A-Za-z])[EI][NS][TF][JP](?![A-Za-z])", re.IGNORECASE)
KO_NUMBER_RE = re.compile(
    r"\d[\d,]*(?:\.\d+)?\s?(?:만\s?원|억|원|%|퍼센트|배|시간|분|초|일|주|개월|달|년|살|번|명|개|위|kg|cm)"
    r"|(?<![가-힣])(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무)\s?(?:번|명|살|달|시간|개|가지|마디)")

# ---- Korean ----------------------------------------------------------------
# Korean is agglutinative: "헤어졌는데" carries the stake inside one word, so
# these are matched as stems inside each 어절, not as whole tokens.
KO_STAKES = [
    "절대", "아무도", "아무것도", "몰랐", "모르", "실수", "후회", "망했", "망함", "망치",
    "잃", "날렸", "손해", "틀렸", "틀린", "최악", "버렸", "그만", "하지 마", "하지마",
    "말고", "대신", "비밀", "진짜", "사실은", "솔직히 말", "경고", "위험", "속았", "거짓",
    "는데", "지만", "인데", "근데", "하필", "결국", "아직", "이미", "벌써", "없이", "뿐",
    "공짜", "무료", "차였", "차인", "헤어지", "헤어졌", "이별", "싸우", "싸웠", "싸움",
    "바람", "읽씹", "안읽씹", "권태기", "질투", "고백", "썸", "집착", "서운", "삐졌", "삐짐",
    "레드플래그", "손절", "환승", "재회", "궁합", "상극", "찰떡",
]
KO_NEGATION_RE = re.compile(r"(?:^|\s)(?:안|못)\s|않|못하|없[다어었는]|아니")
KO_WEAK_OPENERS = [
    "안녕", "여러분", "오늘은", "오늘 영상", "이번 영상", "자 ", "음", "어 ", "그래서",
    "혹시", "솔직히", "그냥", "일단", "다들", "구독",
]
KO_IMPERATIVE_RE = re.compile(r"(?:해|봐|마|줘|와|가|둬|라|세요|십시오|하자|보자)[.!?]?\s*$|^[^ ]+(?:지 마|하지마)")
KO_YOU_RE = re.compile(r"(?:^|\s)(?:너|니가|네가|너의|너한테|당신|여러분|자기|자기야|님)")
KO_ME_RE = re.compile(r"(?:^|\s)(?:나|내가|내|나는|난|저|제가|저는|전|우리|우린)(?:\s|$|[가-힣])")


def is_korean(text):
    return len(HANGUL_RE.findall(text)) >= max(3, len(re.sub(r"\s", "", text)) * 0.3)


def ko_stake_hits(text):
    hits = [s for s in KO_STAKES if s in text]
    if KO_NEGATION_RE.search(text):
        hits.append("부정(안/못/없)")
    return sorted(set(hits))


def ko_token_has_payload(token):
    return (any(s in token for s in KO_STAKES) or bool(re.search(r"\d", token))
            or bool(MBTI_RE.search(token)))
NUMBER_RE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?"                       # money, whole
    r"|\b\d[\d,]*(?:\.\d+)?\s?"                      # a figure, with or
    r"(?:%|k\b|x\b|hrs?\b|hours?\b|mins?\b|minutes?\b"  # without a unit
    r"|days?\b|weeks?\b|months?\b|years?\b)?",
    re.IGNORECASE)
PROPER_RE = re.compile(r"(?<!^)\b[A-Z][a-z]{2,}\b")
HASHTAG_RE = re.compile(r"(?:^|\s)#\w+")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")

# Spoken hooks say their numbers out loud. "Zero dollars" and "twenty grand"
# are as concrete as "$0" and "$20,000", and counting only digits missed them.
# "one" and "first" are deliberately absent: they are filler far more often
# than they are a quantity.
SPOKEN_NUMBERS = {
    "zero", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "fifteen", "twenty", "thirty", "forty", "fifty",
    "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
    "billion", "dozen", "half", "twice", "triple",
}
MONEY_WORDS = {
    "dollars", "dollar", "bucks", "grand", "percent", "cents",
    "millionaire", "billionaire", "revenue", "profit", "salary", "rent",
}

# Words that put something on the line. A hook with none of these is a
# statement; a hook with one is a reason to keep watching.
STAKES = {
    "stop", "never", "wrong", "mistake", "mistakes", "lost", "lose", "losing",
    "cost", "costs", "broke", "broken", "failed", "failure", "fail", "nobody",
    "no", "not", "don't", "dont", "doesn't", "didn't", "can't", "won't",
    "quit", "quitting", "fired", "deleted", "delete", "killed", "kills", "kill",
    "replaced", "replaces", "cut", "beat", "free", "paid", "charged", "hired",
    "saved", "first",
    "banned", "illegal", "worst", "hate", "hated", "wasted", "waste", "scam",
    "lie", "lied", "lying", "truth", "secret", "hidden", "stole", "stolen",
    "before", "until", "instead", "but", "except", "unless", "problem",
    "risk", "danger", "warning", "regret", "wish", "should", "shouldn't",
    "still", "already", "only", "without", "versus", "vs", "actually",
}

# Openers that spend the first second saying nothing.
WEAK_OPENERS = [
    "so", "ok", "okay", "hey", "hi", "hello", "guys", "yo", "alright",
    "welcome", "today", "basically", "honestly", "look", "listen", "um",
    "just", "let", "lets", "let's", "i wanted", "i want", "one of",
    "have you", "did you", "do you", "are you", "in this", "in today",
    "the thing", "a lot", "there is", "there are", "this is", "it is",
    "as a", "when it", "if you've", "you know",
]

# Imperatives that earn the front position.
IMPERATIVES = {
    "stop", "steal", "copy", "delete", "try", "watch", "read", "save",
    "use", "build", "make", "write", "send", "take", "start", "quit",
    "never", "always", "don't", "dont", "do", "put", "run", "check",
}

DEALBREAKERS = [
    (re.compile(r"(?i)^\s*(?:stop scrolling|don'?t scroll)"),
     "Opens with \"stop scrolling\". Asking for attention proves you have not earned it."),
    (re.compile(r"(?i)\b(?:in (?:this|today'?s) (?:video|reel)|i'?m going to show you|i'?ll show you how)\b"),
     "Video preamble. Delete it and open on the payoff."),
    (re.compile(r"(?i)^\s*(?:hey |hi |what'?s up |welcome )"),
     "Greeting. Nobody came to the feed to be greeted."),
    (re.compile(r"^\s*(?:안녕하세요|안녕|여러분 안녕)"),
     "인사로 시작. 피드에 인사 받으러 온 사람은 없어요. 결론 문장부터 시작하세요."),
    (re.compile(r"(?:이번|오늘) 영상(?:에서는|은)|보여\s?드릴게요|알려\s?드릴게요|알아보겠습니다|소개해\s?드릴게요"),
     "영상 예고 멘트. 지워버리고 결론부터 말하세요."),
    (re.compile(r"^\s*(?:스크롤 멈춰|넘기지 마)"),
     "\"스크롤 멈춰\"로 시작. 주의를 달라고 하는 건 아직 못 끌었다는 뜻이에요."),
    (HASHTAG_RE,
     "Hashtag in the hook. Hashtags belong at the bottom of the caption, if anywhere."),
    (EMOJI_RE,
     "Emoji in the hook. On-screen text at hook size has room for words or for an emoji, not both."),
]


def clamp(n):
    return max(0.0, min(100.0, n))


def words(text):
    # "$18,000" is one word when it is spoken, so it is one word here too.
    return WORD_RE.findall(re.sub(r"(?<=\d),(?=\d)", "", text))


def check_length(text):
    """A hook has to land before the thumb moves. Roughly two seconds."""
    w = words(text)
    n = len(w)
    secs = n / 2.75                      # ~165 words per minute, spoken
    chars = len(text.strip())
    if 5 <= n <= 12:
        score = 100.0
    elif n < 5:
        score = clamp(100 - (5 - n) * 20)
    else:
        score = clamp(100 - (n - 12) * 11)
    if chars > 60:                       # two lines of big on-screen text
        score -= 12
    return clamp(score), f"{n} words, {chars} chars, ~{secs:.1f}s spoken (want 5-12 words)"


def check_specificity(text):
    """One concrete thing beats three abstract ones."""
    nums = [n.strip() for n in NUMBER_RE.findall(text) if n.strip()]
    propers = set(PROPER_RE.findall(text))
    low = [w.lower().strip("'’") for w in words(text)]
    spoken = [w for w in low if w in SPOKEN_NUMBERS or w in MONEY_WORDS]
    hits = len(nums) + len(propers) + len(spoken)
    score = 15.0 if hits == 0 else clamp(45 + hits * 30)
    found = ", ".join(nums[:2] + sorted(propers)[:2] + spoken[:2])
    return score, (f"{hits} concrete marker(s)" + (f": {found}" if found else
                   " - no number, no name, nothing checkable"))


def check_stakes(text):
    """Tension, cost, negation. Something the viewer might lose."""
    w = [x.lower().strip("'’") for x in words(text)]
    hits = [x for x in w if x in STAKES]
    markers = sorted(set(hits))
    if re.search(r"\$\s?\d", text):
        markers.append("a price")
    n = len(markers)
    score = {0: 20.0, 1: 70.0}.get(n, 100.0)
    detail = f"{n} tension marker(s)" + (f": {', '.join(markers[:4])}" if markers else
                                         " - nothing is at stake in this line")
    return clamp(score), detail


def check_frontload(text):
    """The interesting word cannot be in position nine."""
    w = words(text)
    if not w:
        return 0.0, "empty"
    low = [x.lower().strip("'’") for x in w]
    opener = " ".join(low[:2])
    penalty = 0
    hit_opener = None
    for weak in WEAK_OPENERS:
        if opener.startswith(weak) or low[0] == weak:
            penalty, hit_opener = 30, weak
            break
    payload = None
    for i, token in enumerate(low):
        if (token in STAKES or token in SPOKEN_NUMBERS or token in MONEY_WORDS
                or NUMBER_RE.match(w[i]) or (i and PROPER_RE.match(w[i]))):
            payload = i
            break
    if payload is None:
        base = 30.0
        where = "no payload word anywhere in the line"
    elif payload <= 3:
        base = 100.0
        where = f"payload at word {payload + 1}"
    elif payload <= 6:
        base = 70.0
        where = f"payload at word {payload + 1}, could move forward"
    else:
        base = 40.0
        where = f"payload at word {payload + 1}, too late"
    detail = where + (f"; weak opener \"{hit_opener}\"" if hit_opener else "")
    return clamp(base - penalty), detail


def check_address(text):
    """Aimed at one viewer, or floating in the air."""
    low = text.lower()
    w = [x.lower().strip("'’") for x in words(text)]
    if re.search(r"\b(you|your|you're|youre|yourself)\b", low):
        return 100.0, "speaks to the viewer"
    if w and w[0] in IMPERATIVES:
        return 90.0, f"imperative opener (\"{w[0]}\")"
    if re.search(r"\b(i|my|me|we|our)\b", low):
        return 70.0, "first person, no viewer named"
    return 35.0, "third person, nobody in the room"


def ko_check_length(text):
    """Korean is timed by syllables, not words: ~6 syllables a second spoken."""
    eojeol = text.split()
    syl = len(HANGUL_RE.findall(text)) + len(re.findall(r"[A-Za-z]+|\d+", text)) * 2
    secs = syl / 6.0
    if 1.2 <= secs <= 3.5:
        score = 100.0
    elif secs < 1.2:
        score = clamp(100 - (1.2 - secs) * 60)
    else:
        score = clamp(100 - (secs - 3.5) * 25)
    chars = len(text.strip())
    if chars > 40:                       # two lines of big on-screen Hangul
        score -= 12
    return clamp(score), (f"{len(eojeol)}어절, {syl}음절, 말하면 ~{secs:.1f}초 "
                          f"(1.2~3.5초 권장)")


def ko_check_specificity(text):
    nums = [m.strip() for m in KO_NUMBER_RE.findall(text) if m.strip()]
    bare = [m for m in re.findall(r"\d[\d,]*", text)
            if not any(m in n for n in nums)]
    mbti = sorted({m.upper() for m in MBTI_RE.findall(text)})
    latin = set(PROPER_RE.findall(text))
    found = nums + bare + mbti + sorted(latin)
    hits = len(found)
    score = 15.0 if hits == 0 else clamp(45 + hits * 30)
    return score, (f"구체적 표지 {hits}개" + (f": {', '.join(found[:4])}" if found else
                   " - 숫자도, MBTI도, 이름도 없음"))


def ko_check_stakes(text):
    markers = ko_stake_hits(text)
    if re.search(r"\d\s?(?:만\s?원|원|억)", text):
        markers.append("금액")
    n = len(markers)
    score = {0: 20.0, 1: 70.0}.get(n, 100.0)
    return clamp(score), (f"긴장 표지 {n}개" + (f": {', '.join(markers[:4])}" if markers else
                          " - 잃을 것도, 반전도 없음"))


def ko_check_frontload(text):
    toks = text.split()
    if not toks:
        return 0.0, "empty"
    penalty, hit = 0, None
    head = text.lstrip()
    for weak in KO_WEAK_OPENERS:
        if head.startswith(weak):
            penalty, hit = 30, weak.strip()
            break
    payload = next((i for i, t in enumerate(toks) if ko_token_has_payload(t)), None)
    if payload is None:
        base, where = 30.0, "핵심 단어가 문장 어디에도 없음"
    elif payload <= 2:
        base, where = 100.0, f"핵심이 {payload + 1}번째 어절"
    elif payload <= 4:
        base, where = 70.0, f"핵심이 {payload + 1}번째 어절, 더 앞으로"
    else:
        base, where = 40.0, f"핵심이 {payload + 1}번째 어절, 너무 늦음"
    return clamp(base - penalty), where + (f"; 약한 시작 \"{hit}\"" if hit else "")


def ko_check_address(text):
    if KO_YOU_RE.search(text):
        return 100.0, "시청자에게 직접 말함"
    first = " ".join(text.split()[:2])
    if MBTI_RE.search(first):
        # Naming a type up front speaks straight to every viewer of that type:
        # on an MBTI account it does the job "you" does elsewhere.
        return 95.0, "앞부분에서 유형 호명 (그 유형 시청자에게 말 거는 효과)"
    if KO_IMPERATIVE_RE.search(text.strip()):
        return 90.0, "명령/권유형"
    if KO_ME_RE.search(text) or re.search(r"(?:었|았|였|했|렸|졌|봤|됐|왔|갔|켰|썼)(?:는데|어요|어|다|죠|거든)", text):
        return 70.0, "1인칭 경험담, 시청자 호명 없음"
    return 35.0, "3인칭 설명, 말 거는 대상 없음"


CHECKS = ["LENGTH", "SPECIFICITY", "STAKES", "FRONTLOAD", "ADDRESS"]


def run(text):
    if is_korean(text):
        results = {
            "LENGTH": ko_check_length(text),
            "SPECIFICITY": ko_check_specificity(text),
            "STAKES": ko_check_stakes(text),
            "FRONTLOAD": ko_check_frontload(text),
            "ADDRESS": ko_check_address(text),
        }
    else:
        results = {
            "LENGTH": check_length(text),
            "SPECIFICITY": check_specificity(text),
            "STAKES": check_stakes(text),
            "FRONTLOAD": check_frontload(text),
            "ADDRESS": check_address(text),
        }
    flags = [msg for pattern, msg in DEALBREAKERS if pattern.search(text)]
    scores = [results[c][0] for c in CHECKS]
    # The weakest property caps the hook, same logic as detect.py: one bad
    # property is enough for the thumb to keep moving.
    overall = statistics.mean(scores) * 0.6 + min(scores) * 0.4 - len(flags) * 15
    overall = clamp(overall)
    verdict = "STRONG" if overall >= 70 and min(scores) >= 55 and not flags else (
        "OK" if overall >= 50 else "WEAK")
    return results, overall, verdict, flags


def bar(score, width=24):
    filled = round(score / 100 * width)
    return "#" * filled + "." * (width - filled)


def render_one(text, results, overall, verdict, flags, out=sys.stdout):
    print("\nHOOK SCORE", file=out)
    print("=" * 62, file=out)
    print(f"  \"{text.strip()}\"\n", file=out)
    for name in CHECKS:
        score, detail = results[name]
        print(f"  {name:<13} {bar(score)} {score:5.1f}", file=out)
        print(f"  {'':<13} {detail}", file=out)
    print("-" * 62, file=out)
    print(f"  {'HOOK SCORE':<13} {bar(overall)} {overall:5.1f}   {verdict}", file=out)
    for f in flags:
        print(f"\n  DEALBREAKER  {f}", file=out)
    if verdict != "STRONG":
        weakest = min(CHECKS, key=lambda c: results[c][0])
        print(f"\n  Weakest property: {weakest}. Fix that one and re-run.", file=out)
    print("", file=out)


def render_table(rows, out=sys.stdout):
    print("\nHOOK RANKING\n" + "=" * 78, file=out)
    for i, r in enumerate(rows, 1):
        mark = "->" if i == 1 else "  "
        hook = r["hook"] if len(r["hook"]) <= 62 else r["hook"][:59] + "..."
        print(f"{mark} {r['score']:5.1f} {r['verdict']:<7} {hook}", file=out)
        print(f"        weakest: {r['weakest']} ({r['checks'][r['weakest']]['score']:.0f})", file=out)
        for f in r["flags"]:
            print(f"        dealbreaker: {f}", file=out)
    print("\nShoot the top one. If the top one is under 50, none of these are the hook.\n",
          file=out)


def main():
    ap = argparse.ArgumentParser(description="Score a Reel hook on five properties.")
    ap.add_argument("input", nargs="?", default="-", help="file with one hook per line, or -")
    ap.add_argument("--hook", help="score a single hook given on the command line")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.hook:
        lines = [args.hook]
    else:
        raw = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
        lines = [l.strip() for l in raw.splitlines() if l.strip()]
    if not lines:
        print("nothing to score", file=sys.stderr)
        sys.exit(2)

    payload = []
    for line in lines:
        results, overall, verdict, flags = run(line)
        payload.append({
            "hook": line,
            "checks": {k: {"score": round(v[0], 1), "detail": v[1]} for k, v in results.items()},
            "weakest": min(CHECKS, key=lambda c: results[c][0]),
            "flags": flags,
            "score": round(overall, 1),
            "verdict": verdict,
        })

    if args.json:
        print(json.dumps(payload if len(payload) > 1 else payload[0], indent=2, ensure_ascii=False))
        return

    if len(payload) == 1:
        results, overall, verdict, flags = run(lines[0])
        render_one(lines[0], results, overall, verdict, flags)
    else:
        render_table(sorted(payload, key=lambda r: -r["score"]))

    sys.exit(0 if max(p["score"] for p in payload) >= 70 else 1)


if __name__ == "__main__":
    main()
