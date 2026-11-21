# KBO-Listen: 야구 중계를 듣고 볼카운트 맞히기

야구 중계 음성을 듣고, **지금 이 순간의 볼-스트라이크-아웃(B-S-O)**을 맞히는 음성인식 챌린지입니다.

> 아주대학교 Automatic Speech Recognition (2026 가을) 챌린지 과제

- 데이터셋: [hyeonmin1/kbo-listen](https://huggingface.co/datasets/hyeonmin1/kbo-listen) (Hugging Face)
- 홈페이지: https://jhm991231.github.io/kbo-listen/
- 지금 버전은 **v2** (2,600클립, 70시간, 목소리 12명). 수업 제출 때의 v1은 [아래](#v1)에서 받을 수 있습니다.

```
🎙️ "원아웃, 타석에는 김도영. … 바깥으로 살짝 벗어납니다. … 배트가 허공을 가릅니다."
                                                                 ▶ t = 21.4초  →  1볼 1스트라이크 1아웃
```

## 왜 어려운가

받아쓰기만 잘해서는 풀리지 않습니다. 실제 중계처럼

- 캐스터가 판정을 **매번 말하지 않고** (`카운트 투앤원`처럼 가끔 정리해 줄 뿐)
- **"볼", "스트라이크" 같은 단어 없이 묘사로** 전하고 ("바깥으로 흘러 나갑니다", "배트가 허공을 가릅니다")
- 해설위원이 **판정 단어가 들어간 일반론**을 섞습니다 ("풀카운트까지 가면 투수도 부담이 크죠" — 지금 카운트가 아님)

그래서 음성을 정확히 받아쓰는 것(ASR)과 **그 말이 경기 상태를 어떻게 바꾸는지 이해하는 것**이 모두 필요합니다.
베이스라인 ASR 두 개 모두 받아쓰기 오류율(CER)이 5% 안팎인데, Hard 트랙 점수는 70% 언저리에서 멈춥니다.

## 과제

- **입력**: 반 이닝 분량의 중계 음성(평균 약 97초)과 질의 시각 목록
- **출력**: 각 질의 시각 t에서의 B-S-O (`b` 0–3, `s` 0–2, `o` 0–2, 3아웃 직후는 `o` 3)
- 질의는 판정이 전달된 직후, 다음 발화가 시작되기 전에 놓입니다. 그 시점까지 들은 말만으로 답할 수 있습니다.
- 판정이 생략되어 아직 알 수 없는 구간에는 질의를 두지 않습니다 (뒤에 나오는 카운트 언급으로 확인 가능해진 뒤에만 질의).

## 데이터셋

| split | 시즌 | 클립 (Easy / Hard) | 음성 | 질의 | 공개 |
|---|---|---|---|---|---|
| train | 2023 · 2024 · 2025 절반 | 2,000 (1,000 / 1,000) | 53.8시간 | 32,289 | 음성, 질의, 정답, 대본 |
| dev | 2025 나머지 절반 | 200 (100 / 100) | 5.5시간 | 3,312 | 음성, 질의, 정답 |
| test | 2026 | 400 (150 / 250) | 11.0시간 | 6,564 | 음성, 질의 (정답 비공개) |

총 **2,600클립, 70.3시간**. 경기 단위로 split을 나눠 같은 경기가 두 split에 걸치지 않습니다.

### 트랙

| | Easy | Hard |
|---|---|---|
| 판정 생략 | 없음 | 생략 가능한 투구의 50% (같은 타석에서 뒤에 카운트 언급이 있는 투구만) |
| 해설위원 | 맞장구·코멘트 | 더 자주 + **방해 코멘트** (판정 단어가 들어간 일반론) |
| 위치로만 전하는 판정 | 없음 | 볼·스트라이크 판정의 절반 ("바깥쪽 꽉 찬 공", "몸쪽 낮았고요") |
| 대본 | 템플릿 | **LLM 의역** (판정 단어 없는 묘사가 많음) |
| 드문 이벤트 | 없음 | 절반의 클립 (피치클락 위반, 투구 없는 볼넷, 주루사) |

두 트랙 모두 홈런·장타·경기 막판 접전 장면은 흥분한 말투로 읽습니다.

### 파일 형식

```
{split}/
  audio/{clip_id}.wav      24kHz mono
  queries.json             {"clip_id": [t1, t2, ...]}
  gt.json                  {"clip_id": [{"t": 13.59, "b": 0, "s": 1, "o": 0}, ...]}   (test 제외)
  scripts.jsonl            발화별 텍스트·화자·시작/끝 시각 (train만). 의역한 발화는 템플릿 원문 orig, 흥분 발화는 excite
  meta.jsonl               트랙, 태그, 시즌, 목소리, 트랙 설정 값
```

### 받기

평가에 필요한 파일은 저장소의 `dataset/`에 들어 있습니다: dev·test의 질의와 메타, dev 정답, dev 음성 샘플 5클립.
전체 음성(약 12GB)은 [Hugging Face](https://huggingface.co/datasets/hyeonmin1/kbo-listen)에 있고, 아래 명령으로 `dataset/`에 받습니다.

```bash
pip install huggingface_hub
python -m kbolisten.download --splits dev test     # train도 받으려면 --splits train dev test
```

### 만든 방법

실제 중계 음성은 저작권 때문에 배포할 수 없어서, **실제 KBO 경기 기록을 바탕으로 중계를 합성**했습니다.

1. **정답**: KBO 투구 단위 기록([slothman3878/kbo_playbyplay](https://huggingface.co/datasets/slothman3878/kbo_playbyplay), CC BY 4.0)을 반 이닝 클립으로 자르고, 투구마다 B-S-O를 계산 (기록과 재생 결과 불일치 0건)
2. **대본**: 실제 중계 말투를 참고한 템플릿으로 캐스터·해설위원 대본 생성 (`kbolisten/script.py`)
3. **의역 (Hard)**: Gemma 4 31B가 판정 발화와 해설을 다시 쓰고, EXAONE 4.5 33B가 원문을 모른 채 문장만 보고 판정을 분류해 원래 판정과 같을 때만 채택 (`kbolisten/paraphrase.py`). 의역 대상 23,879줄 중 20,514줄(85.9%) 반영, 나머지는 템플릿 원문
4. **음성**: [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2)로 **가상의 목소리 12명**(캐스터 7, 해설위원 5)을 설계해 합성. 실존 인물의 목소리는 쓰지 않았습니다.
   흥분 장면은 말투 지시를 붙여 읽고, 목소리별 음량을 맞추고, 말끝이 툭 끊긴 문장은 다시 뽑았습니다.

**의역 품질 (사람 블라인드 점검, 100문장)**: 판정 일치 **99%** (판정 문장 75/75, 해설 24/25), 어색한 표현 2%.
Hard 트랙에는 사람이 들어도 판정이 애매한 발화가 소수 포함될 수 있습니다.

## 평가

주 지표는 **exact**: 질의에서 B, S, O 세 값이 모두 맞은 비율. 빠진 질의는 오답으로 셉니다.
보조 지표로 B, S, O 각각의 정확도와 트랙별 점수를 함께 봅니다.

```bash
python -m kbolisten.evaluate --gt dataset/dev/gt.json --pred my_pred.json --meta dataset/dev/meta.jsonl
```

예측 파일은 정답 파일과 같은 형식입니다: `{"clip_id": [{"t": 13.59, "b": 0, "s": 1, "o": 0}, ...]}`

## 베이스라인

```
음성 → ASR (단어별 시각) → 키워드 규칙으로 판정 추출 → 상태머신 → 질의 시각별 B-S-O
```

| ASR | CER | dev | test | test Easy | test Hard |
|---|---|---|---|---|---|
| Whisper large-v3 + silero VAD | 4.9% | **78.6%** | **78.1%** | 88.1% | **71.8%** |
| Qwen3-ASR-1.7B + ForcedAligner | 5.8% | 77.9% | 76.9% | **89.4%** | 68.9% |
| (찍기 기준선: 모든 질의에 0-0-0) | - | 3.4% | 3.4% | 2.6% | 3.9% |

exact 기준, dev 200클립(질의 3,312개) · test 400클립(질의 6,564개). 코드는 `notebooks/08_baseline_rules.ipynb`.

- 키워드 규칙은 일부러 단순하게 만들었고, dev·train 오답만 보고 고쳤습니다 (test는 보지 않음). dev와 test 점수 차이는 1%p 안쪽입니다.
- Whisper는 30초 단위로 기계적으로 자르면 조각 경계에서 말이 빠지거나 두 번 들어가고 무음에서 문장을 지어냅니다 (v1 CER 12.5%).
  silero VAD로 말소리 구간을 찾아 25초 이하로 묶어 넣으면(WhisperX 방식) CER 4.9%로 줄어듭니다.
- 같은 규칙을 v1 받아쓰기에도 적용해 보면 Qwen3-ASR test exact가 v1 76.6% / v2 76.9%로 거의 같습니다.
  v2는 목소리와 표현이 다양해져 CER은 올랐지만(3.8% → 5.8%), 판정을 알아듣는 난이도는 v1과 비슷합니다.

### 참가자용 도구: 상태머신

야구 규칙(4볼 볼넷, 3스트라이크 삼진, 2스트라이크 뒤 파울 등)은 `kbolisten/state_machine.py`가 처리합니다.
음성에서 **무슨 일이 일어났는지**만 알아내 넣으면 B-S-O를 계산해 줍니다. 사용은 자유입니다.

```python
from kbolisten.state_machine import answer_queries

actions = [(12.5, "strike", {}), (14.3, "ball", {}), (17.4, "in_play", {"outs": 1})]
pred = answer_queries(actions, query_times=[13.0, 15.0, 18.0])
```

## 재현

모든 단계는 Colab 노트북입니다. 시드를 고정해서 같은 클립·대본·목소리 배정이 나옵니다 (TTS 음성과 LLM 의역은 실행마다 조금씩 달라질 수 있어, 배포 데이터 자체를 기준으로 삼습니다).

| 노트북 | 내용 | GPU |
|---|---|---|
| 01 · 02 · 03 | 경기 기록 탐색, 상태머신 검증, 클립별 정답 생성 (`labels_all.jsonl`) | 없음 |
| 04 · 04b | 대본 템플릿, 실제 중계 말투 분석 (원문 자막은 저작권 때문에 저장소에 없음) | 없음 |
| 05 · 05b · 05c | v1 목소리 설계 (Qwen3-TTS) | 아무 GPU |
| 05d | v2 목소리 설계·청취 (VoxCPM2, Ming), 참조 음성 다듬기 | L4 |
| 07 (07s · 07j) | Hard 트랙 LLM 의역 + 검증 + 사람 점검 표본 (생성·검증 모델 비교 실험) | A100 · G4 |
| 06 | TTS 합성, 질의·정답 생성 | L4 한 세션 약 70시간 (세션 여러 개로 나눠 돌릴 수 있음) |
| 08 | 베이스라인 (Whisper + VAD, Qwen3-ASR) | L4 이상 |
| 09 | split별 배포 파일 + Hugging Face 업로드 | 없음 |

노트북의 `MODE`를 `"pilot"`(20클립, 설계 검증)이나 `"main"`(본 데이터셋)으로 정해 07 → 06 → 08 순서로 실행합니다.
클립 샘플링·트랙 설정은 `kbolisten/build.py`, 노트북은 Google Drive `kbo-listen/` 폴더를 작업 공간으로 씁니다.

### 설계 과정 (파일럿 20클립, Whisper 베이스라인)

| 버전 | 바꾼 것 | Easy | Hard |
|---|---|---|---|
| v1 | 태그로 Hard 정의 | Hard가 오히려 쉬움 | |
| v3 | 판정 생략 + 해설위원 + 방해 코멘트 | 약 80% | 약 72% |
| v4 | 두 트랙 모두 LLM 의역 | 68.4% | 67.5% ← 트랙 차이 사라짐 |
| v5 | **Hard만 의역** (데이터셋 v1) | 82.9% | 62.9% |
| v6 | 데이터셋 v2: 목소리 12명, 의역 모델 교체, 방해 코멘트 줄이고 위치 묘사 늘림 | | |

## 저장소 구조

```
dataset/             평가용 파일 (dev·test 질의·메타, dev 정답, dev 음성 샘플 5클립)
kbolisten/
  script.py          경기 기록 → 중계 대본 (템플릿, 해설위원, 판정 생략, 흥분 장면)
  paraphrase.py      LLM 의역 프롬프트·형식 검사·블라인드 검증
  build.py           클립 샘플링, 트랙별 설정, 목소리 배정
  state_machine.py   B-S-O 상태머신 (참가자 제공)
  evaluate.py        평가
  download.py        Hugging Face에서 음성 받기
  audit.py           의역 사람 점검 페이지·채점
notebooks/           01 ~ 09
voices/              v2 참조 음성 12개 (캐스터 7, 해설위원 5, 가상 목소리)와 voices.json (설계 설명·시드)
```

## v1

수업 제출(2026-10) 때의 데이터셋 v1은 1,300클립·35시간, 목소리 5명(Qwen3-TTS), 의역 Qwen3-32B · 검증 Gemma 3 27B였습니다.

- 코드: GitHub 태그 [`v1.0`](https://github.com/jhm991231/kbo-listen/tree/v1.0)
- 데이터: Hugging Face revision `v1.0` → `python -m kbolisten.download --revision v1.0 --out dataset_v1`

## 라이선스와 출처

- 이 저장소의 코드: [MIT](LICENSE)
- 데이터셋 v2 (음성, 질의, 정답, 대본): **CC BY-NC 4.0** (비상업). 의역 검증에 쓴 EXAONE 4.5가 비상업 라이선스라서입니다. v1은 CC BY 4.0
- 경기 기록: [slothman3878/kbo_playbyplay](https://huggingface.co/datasets/slothman3878/kbo_playbyplay) (CC BY 4.0)
- 음성 합성: [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) (OpenBMB, Apache 2.0). 목소리 1명(`caster_m35_nasal_mg`)은 Ming-3.0-tts-0.5b (inclusionAI, MIT)로 설계
- 의역: Gemma 4 31B (Google, Apache 2.0)
- 의역 검증: EXAONE 4.5 33B (LG AI Research, EXAONE AI Model License 1.2 - NC). 판정 라벨만 쓰고, 대본에는 EXAONE이 만든 문장이 없습니다
- 베이스라인: Whisper large-v3 (MIT), silero-vad (MIT), Qwen3-ASR-1.7B (Apache 2.0)

## 한계

- 합성 음성만 있고 실제 중계 음성 평가는 없습니다. 관중 소음도 없습니다.
- 목소리 12명이 모든 split에 나옵니다 (처음 듣는 목소리에 대한 일반화는 측정하지 않음).
- 질의 대상은 B-S-O뿐입니다 (점수·주자는 다루지 않음).
- 의역에는 어색한 표현이 조금 섞여 있습니다 (사람 점검 2%).
