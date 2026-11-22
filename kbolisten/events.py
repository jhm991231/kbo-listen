"""발화·단어 → '일' 분류기용 라벨과 변환 (10·11: 발화 분류, 12: 단어 태깅)

베이스라인(08)은 키워드 규칙으로 일을 뽑는다. 여기서는 발화 하나를 아래 라벨 중 하나로 분류하고,
라벨을 상태머신(state_machine.py) 입력으로 바꾼다. 상태머신은 그대로 쓴다.

정답 라벨은 train 대본에서 자동으로 만든다: 판정 발화(kind=call)에는 event_idx가 있어서
경기 기록의 실제 결과를 쓰고, 카운트·아웃 언급과 타자 소개는 발화 종류(kind)로 정한다.
숫자는 분류기가 '카운트 언급'이나 '타자 소개'로 고른 문장에서만 정규식으로 읽는다
(방해 해설 속 '풀카운트' 같은 말은 none으로 분류돼 무시된다).
"""
import bisect
import re

LABELS = ["none", "ball", "strike", "foul", "walk", "hit", "out", "double_play", "triple_play",
          "restate", "batter"]
IN_PLAY = {"hit": 0, "out": 1, "double_play": 2, "triple_play": 3}
STRIKE_CODES = {"T", "S", "V", "W"}  # 루킹, 헛스윙, 번트 헛스윙, 2S 번트 파울
WALK_ENDS = {"walk", "hit_by_pitch"}


def event_label(e, outs_before):
    """경기 기록 이벤트 하나 → 라벨. outs_before = 이 이벤트 직전 아웃 수"""
    if "pa_end" in e:
        gained = e["o"] - outs_before
        if gained == 0 and e["pa_end"] in WALK_ENDS:
            return "walk"
        return ["hit", "out", "double_play", "triple_play"][gained]
    if e["type"] == "auto_ball" or e.get("result") == "B":
        return "ball"
    if e["type"] == "auto_strike" or e.get("result") in STRIKE_CODES:
        return "strike"
    if e.get("result") == "F":
        return "foul"
    raise ValueError(f"라벨 없는 이벤트: {e}")


def examples(utts, events):
    """대본 한 클립 → [{"text", "label", "end", "kind", "loc", "para"}]. 발화 하나가 예시 하나
    loc = 판정 단어 없는 위치 묘사, para = LLM 의역한 발화 (분석용)"""
    labels, outs = [], 0
    for e in events:
        labels.append(event_label(e, outs))
        outs = e["o"]
    out = []
    for u in utts:
        if u["kind"] == "call":
            label = labels[u["event_idx"]]
        elif u["kind"] in ("restate", "inning_end"):  # '쓰리아웃, 공수 교대합니다'도 아웃 언급
            label = "restate"
        elif u["kind"] == "batter":
            label = "batter"
        else:  # intro, pitcher, comment, distract, backchannel
            label = "none"
        out.append({"text": u["text"], "label": label, "end": u["end"], "kind": u["kind"],
                    "loc": bool(u.get("loc")), "para": "orig" in u})
    return out


# --- 숫자 읽기 (08 키워드 규칙의 보정 규칙과 같은 표기 변형만 받는다) ---
NUM = {"노": 0, "원": 1, "투": 2, "두": 2, "쓰리": 3, "쓰": 3, "0": 0, "1": 1, "2": 2, "3": 3}
N = r"(노|원|투|두|쓰리|쓰|[0-3])"
P = r"[\s,.]*"
COUNT_PATTERNS = [
    (re.compile(r"풀\s?카운트"), lambda m: (3, 2)),
    (re.compile(N + P + r"(?:앤|엔|&|-)" + P + N), lambda m: (NUM[m[1]], NUM[m[2]])),
    (re.compile(N + P + r"볼" + P + N + P + r"스트라이크"), lambda m: (NUM[m[1]], NUM[m[2]])),
    (re.compile(r"(원|투|두|쓰리|[1-3])\s?볼(?!넷)"), lambda m: (NUM[m[1]], 0)),  # '투볼' = 2-0
]
OUTS = re.compile(N + r"\s?아웃")


def parse_count(text):
    """문장에서 카운트 언급을 읽는다. 여러 개면 맨 뒤 것 (앞에 섞인 방해 해설 '풀카운트까지 가면…'보다
    라벨이 붙은 끝 단어에 가까운 언급이 맞다). 끝 위치가 같으면 더 긴 것 ('쓰리볼 원 스트라이크' > '쓰리볼')"""
    best = None
    for pattern, make in COUNT_PATTERNS:
        for m in pattern.finditer(text):
            key = (m.end(), m.end() - m.start())
            if best is None or key > best[0]:
                best = (key, make(m))
    return best[1] if best else None


def parse_outs(text):
    ms = list(OUTS.finditer(text))
    return NUM[ms[-1][1]] if ms else None


def to_actions(label, text):
    """라벨 하나 → 상태머신 입력 [(메서드 이름, 인자), ...]"""
    if label in ("ball", "strike", "foul", "walk"):
        return [(label, {})]
    if label in IN_PLAY:
        return [("in_play", {"outs": IN_PLAY[label]})]
    if label == "restate":
        acts = []
        count, outs = parse_count(text), parse_outs(text)
        if count:
            acts.append(("set_count", {"b": count[0], "s": count[1]}))
        if outs is not None:
            acts.append(("set_outs", {"o": outs}))
        return acts
    if label == "batter":
        outs = parse_outs(text)
        return ([("set_outs", {"o": outs})] if outs is not None else []) + [("new_batter", {})]
    return []


def realign(text, words):
    """Qwen3-ForcedAligner의 정렬 단위('공격' '입니다')를 받아쓴 원문 위에 맞춰 띄어쓰기·문장부호를 되살린다
    (08 노트북과 같은 함수). 각 조각 = 직전 단위 끝 ~ 이 단위 끝까지의 원문, 시각은 이 단위의 시각"""
    out, pos = [], 0
    for w in words:
        unit = w["text"].strip()
        i = text.find(unit, pos) if unit else -1
        if i < 0:
            continue
        out.append({"text": text[pos:i + len(unit)], "start": w["start"], "end": w["end"]})
        pos = i + len(unit)
    return out


def group_words(words, regions):
    """받아쓴 단어를 구간(regions = [(시작, 끝)], 시간순)별로 모은다 → [{"text", "start", "end"}]
    단어는 가운데 시각이 들어가는 구간으로, 어느 구간에도 안 들어가면 가장 가까운 구간으로 보낸다.
    구간 끝 시각은 음성 구간의 끝 (단어 시각보다 정확하고, 질의 시각보다 앞선다)"""
    if not regions:
        return []
    buckets = [[] for _ in regions]
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        k = min(range(len(regions)), key=lambda j: 0 if regions[j][0] <= mid <= regions[j][1]
                else min(abs(mid - regions[j][0]), abs(mid - regions[j][1])))
        buckets[k].append(w)
    # 앞 구간에 붙어야 할 문장부호가 다음 구간 맨 앞에 오기도 해서 ('. 스코어 …') 떼어 낸다
    return [{"text": "".join(w["text"] for w in ws).strip().lstrip(".,!? "), "start": a, "end": b}
            for (a, b), ws in zip(regions, buckets) if ws]


def gap_regions(words, min_gap=0.3):
    """비교용: 음성 대신 받아쓴 단어 사이 간격으로 구간을 나눈다"""
    regions = []
    for w in words:
        if regions and w["start"] - regions[-1][1] <= min_gap:
            regions[-1][1] = max(regions[-1][1], w["end"])
        else:
            regions.append([w["start"], w["end"]])
    return [tuple(r) for r in regions]


def merge_pieces(words):
    """ASR 단어 조각을 띄어쓰기 단위 단어로 합친다. 앞에 공백이 없는 조각은 앞 단어에 붙인다
    (Qwen3 정렬 단위 '공격'+'입니다', Whisper가 한 단어를 둘로 쪼갠 경우). 시각은 끝 조각의 끝"""
    out = []
    for w in words:
        text = w["text"]
        if not text.strip():
            continue
        if out and not text[0].isspace():
            head, _, rest = text.partition(" ")
            if rest.strip():
                # '. 스코어': Qwen3 realign 조각은 앞 단어의 문장부호로 시작한다. 문장부호만 앞 단어에 붙이고
                # 시각은 그대로 둔다 (이 조각의 시각은 '스코어'의 시각이라 앞 단어를 한 발화 늦춰 버린다)
                out[-1] = {**out[-1], "text": out[-1]["text"] + head}
                out.append({"text": rest.strip(), "start": w["start"], "end": w["end"]})
            else:  # 한 단어의 뒷조각 ('공격'+'입니다')
                out[-1] = {**out[-1], "text": out[-1]["text"] + head, "end": max(out[-1]["end"], w["end"])}
        else:
            out.append({"text": text.strip(), "start": w["start"], "end": w["end"]})
    return out


def clip_to_speech(words, regions, pad=0.1):
    """단어 끝 시각을 그 단어가 시작한 말소리 구간(VAD)의 끝으로 자른다.
    Whisper는 쉼 앞 단어의 끝을 다음 말이 시작될 때까지 늘려 찍는 일이 많은데, 말소리가 끝났으면 단어도 끝난 것.
    시작 시각이 어느 구간에도 안 들어가면 그대로 둔다. regions = [(시작, 끝)], 시간순"""
    ends = [b for _, b in regions]
    out = []
    for w in words:
        k = bisect.bisect_left(ends, w["start"])  # 시작 시각 이후에 끝나는 첫 구간
        end = w["end"]
        if k < len(regions) and regions[k][0] - pad <= w["start"]:
            end = max(w["start"], min(end, regions[k][1]))
        out.append({**w, "end": end})
    return out


def align_tags(words, utts, utt_examples, shift=0.15):
    """ASR 단어에 정답 라벨 붙이기 (train 받아쓰기로 학습할 때). 단어는 끝 시각이 들어가는 대본 발화의 것으로 보고
    (발화 시작 shift초 전부터 다음 발화 시작 shift초 전까지), 발화 라벨을 그 발화에 속한 마지막 단어에 붙인다.
    끝 시각 기준인 이유: Whisper는 쉼을 다음 단어 시작에 붙이는 일이 많아 시작·가운데 시각은 앞 발화로 넘어간다.
    ASR이 발화를 통째로 빠뜨리면 그 라벨은 버려진다"""
    starts = [u["start"] - shift for u in utts]
    last = {}
    for i, w in enumerate(words):
        k = bisect.bisect_right(starts, w["end"]) - 1
        if k >= 0:
            last[k] = i
    tags = ["none"] * len(words)
    for k, i in last.items():
        tags[i] = utt_examples[k]["label"]
    return tags


def query_windows(words, query_times):
    """질의마다 새로 들어온 단어 범위 [(앞에서 다 본 개수, 이번까지 개수)]. stream_actions와 같은 규칙 (단어 끝 ≤ 질의)"""
    out, done = [], 0
    for t in sorted(query_times):
        j = done
        while j < len(words) and words[j]["end"] <= t:
            j += 1
        if j > done:
            out.append((done, j))
            done = j
    return out


def utterance_tags(utt_examples):
    """발화별 예시(examples()) → 발화마다 (단어 목록, 단어별 라벨). 라벨은 발화의 마지막 단어에만, 나머지는 none"""
    out = []
    for x in utt_examples:
        words = x["text"].split()
        out.append((words, ["none"] * (len(words) - 1) + [x["label"]]))
    return out


def stream_actions(words, query_times, tag_fn, context=48, span=8, log=None):
    """단어 분류(방법 B)로 상태머신 입력을 만든다. 챌린지 규칙대로 질의 시각 t까지 끝난 단어만 쓴다.

    words: [{"text", "end"}] (merge_pieces 결과), tag_fn: 단어 문자열 목록 → 단어별 라벨 목록
    질의마다 새로 들어온 단어를 앞 문맥(최대 context 단어)과 함께 넣고 새 단어의 라벨만 읽는다.
    숫자는 직전 라벨 다음 단어부터 이 단어까지(최대 span 단어)에서 읽는다.
    log에 리스트를 주면 라벨 붙은 단어마다 (시각, 라벨, 숫자 읽은 구간)을 쌓는다 (분석용)"""
    words = sorted(words, key=lambda w: w["end"])
    actions, done, last = [], 0, -1
    for t in sorted(query_times):
        j = done
        while j < len(words) and words[j]["end"] <= t:
            j += 1
        if j == done:
            continue
        lo = max(0, done - context)
        labels = tag_fn([w["text"] for w in words[lo:j]])
        for i in range(done, j):
            label = labels[i - lo]
            if label == "none":
                continue
            text = " ".join(w["text"] for w in words[max(last + 1, i - span + 1):i + 1])
            actions += [(words[i]["end"], name, kw) for name, kw in to_actions(label, text)]
            if log is not None:
                log.append((words[i]["end"], label, text))
            last = i
        done = j
    return actions


def segments_to_actions(segments, labels):
    """segments = [{"text", "end"}], labels = 분류 결과 → answer_queries에 넣을 [(t, 메서드, 인자)]"""
    actions = []
    for seg, label in zip(segments, labels):
        actions += [(seg["end"], name, kw) for name, kw in to_actions(label, seg["text"])]
    return actions
