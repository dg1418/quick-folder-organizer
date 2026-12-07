# 빠른폴더정리

## 1. 프로젝트 개요

바탕화면, 다운로드, 외장하드에 흩어진 파일을 하나의 통합 저장소에 정리하는 로컬 도구입니다. 기존 분류 폴더를 활용해 이동 계획을 보여주고, 사용자가 승인한 파일만 옮깁니다. 저장소에 모인 텍스트 문서는 내용으로 다시 찾을 수 있습니다.

## 2. 설계 및 아키텍처

```mermaid
flowchart LR
    A["CLI / Windows 탐색기 메뉴"] --> B["정리 계획"]
    C[("SQLite · 분류 폴더와 이동 이력")] <--> B
    D["로컬 Ollama · Docker Compose"] <--> B
    I["n8n · 예약 또는 수동 실행"] --> J["FastAPI · 읽기 전용 정리 제안"]
    J --> B
    B --> E["사용자 승인"]
    E --> F["통합 저장소로 이동"]
    F --> C
    A --> G["문서 청크 검색"]
    F --> G
    G --> H["발췌문 표시"]
    G --> D
```

Python CLI가 파일 이동과 복구를 담당합니다. SQLite 파일은 저장소 안에 생성됩니다. Compose는 Ollama와 FastAPI를 실행하고, 선택적으로 n8n을 함께 실행합니다. FastAPI에는 원본 폴더와 저장소가 읽기 전용으로 연결됩니다. Ollama는 로컬 HTTP로 연결하며, 분류 계획에서는 후보 경로 중 하나를 고르고 문서 검색에서는 추출한 근거를 바탕으로 답변을 생성합니다.

## 3. 개발 진행사항

| 범위 | 현재 상태 |
| --- | --- |
| 핵심 정리 흐름 | 미리보기, 승인·취소, 이름 충돌 처리, SQLite 이력, 복구 구현 및 macOS 검증 |
| Windows 탐색기 메뉴 | 등록·제거 명령 구현, Windows 실행 미검증 |
| Local LLM 분류 | Ollama 호출 코드 구현, 실제 모델 실행 미검증 |
| Docker Compose·n8n | Ollama, FastAPI, n8n 구성 및 워크플로 작성, Compose 설정 검사 통과 |
| 문서 검색 | 텍스트·PDF 청킹, 페이지 근거, 키워드·임베딩 검색과 답변 연결 구현 |

### 기획안 10페이지 확장 기능과 수업 연계

| 기획안 기능 | 강의에서 적용할 내용 | 구현 범위 |
| --- | --- | --- |
| RAG 기반 파일 검색 | 07강의 청킹·검색·근거 전달, 04강의 로컬 Ollama, 05강의 답변 프롬프트 | 텍스트와 PDF 페이지를 청크로 나눕니다. 키워드 또는 Ollama 임베딩으로 검색하고, 파일명·페이지·발췌문을 답변 모델에 전달합니다. |
| 중복·유사 파일 탐지 | 07강의 임베딩 유사도 | 후속 후보입니다. 완전 중복은 파일 크기와 SHA-256으로 판별하고, 유사 문서 탐지는 문서 임베딩으로 확장할 수 있습니다. |
| n8n 자동 분류 제안 | 03강의 Compose 구성, 04강의 FastAPI, 11강의 예약 트리거·Webhook | n8n이 매일 오전 9시에 FastAPI를 호출해 최대 5개 정리 제안을 실행 이력에 기록합니다. 수동 시연도 가능합니다. |
| 개인별 정리 규칙 | 05강의 프롬프트 제약, 06강의 구조화된 결과와 도구 호출 | 후속 후보입니다. SQLite에 사용자가 지정한 경로 규칙을 저장하고 정리 계획에 우선 적용할 수 있습니다. |

## 4. 기능 설명 및 실행

Python 3.10 이상으로 프로젝트 폴더에서 아래 명령을 실행합니다. 기본 통합 저장소는 홈 폴더 아래 `빠른폴더정리`이며, `--repository`를 서브커맨드 앞에 넣어 별도의 시연용 저장소를 지정할 수 있습니다.

```bash
python3 organizer.py plan "/정리할/폴더"
python3 organizer.py history
python3 organizer.py search "부산 출장"
python3 organizer.py undo 1
```

- **정리 계획**은 선택 폴더 바로 아래의 일반 파일을 대상으로 합니다. `y`를 입력하면 이동하고, 그 외에는 취소합니다. 이동할 이름이 이미 있으면 `(2)`처럼 번호를 붙입니다.
- **이력과 복구**는 `history`에 표시되는 번호를 사용합니다. 원래 위치에 같은 이름의 파일이 있으면 복구를 중단합니다.
- **문서 검색**은 저장소의 UTF-8 텍스트 파일(`.txt`, `.md`, `.csv`)과 텍스트 층이 있는 PDF에서 파일당 앞 100,000자를 검색합니다. 검색어가 겹치는 상위 3개 청크의 경로와 발췌문을 표시합니다. `search "질문" --model gemma3:1b`를 실행하면 발췌문에 근거한 답변을 요청합니다. Ollama가 로컬에서 실행 중이고 해당 모델이 설치되어 있어야 합니다.
- **AI 정리 계획**은 `plan "/정리할/폴더" --model gemma3:1b`로 실행합니다. Windows에서는 `python organizer.py windows-menu`로 탐색기 메뉴를 등록할 수 있습니다. 해당 메뉴는 `gemma3:1b` 모델을 사용합니다.

## 5. 주요 스크린샷

실제 macOS 시연 출력을 이미지로 옮겼습니다. 경로는 시연 폴더 기준으로 줄였습니다.

![정리 계획 승인과 이동 이력](docs/images/plan-and-history.png)

![통합 저장소에서 부산 출장 문서 검색](docs/images/document-search.png)

## 6. 테스트 검증 결과

| 시나리오 | 확인 결과 |
| --- | --- |
| 계획 확인 후 취소 | 원본이 그대로 유지됨 |
| 기존 폴더와 이름 충돌 | 기존 `문서` 폴더를 재사용하고 새 파일을 `출장 (2).txt`로 보존 |
| 이동 이력과 복구 | 이동 및 복구 상태를 조회하고 원본 내용을 확인 |
| 복구 중 이름 충돌 | 복구가 중단되고 원래 위치의 파일이 보존됨 |
| 문서 검색 | 높은 일치도의 청크가 먼저 표시되고, 일치하지 않으면 안내가 출력됨 |
| Ollama 답변 연동 | 모의 응답으로 발췌문 전달과 답변 출력 확인, 검색 결과가 없을 때 모델 호출 생략 |
| PDF 페이지·임베딩 연결 | 모의 PDF 페이지와 임베딩으로 페이지 근거와 벡터 순위 확인 |
| FastAPI 정리 제안 | 모의 FastAPI 등록과 임시 폴더로 핸들러의 제안 결과 및 파일 보존 확인 |
| Compose·워크플로 | Compose 설정 검사와 워크플로 JSON 연결 확인 |

검증 환경은 macOS 및 임시 저장소입니다. 이 환경에서 Docker 소켓 접근과 Python 의존성 설치가 막혀 실제 컨테이너 기동, PDF 파서·Ollama 실연동, n8n 가져오기, Windows 탐색기 메뉴 실행은 미검증입니다.

## 발표 및 동작 시연

발표와 시연을 **총 9분**으로 구성하고, 종료 후 질문·답변을 진행합니다. 시연 대신 동영상을 사용할 경우에도 발표와 영상의 합계는 10분 이내입니다.

| 시간 | 발표·시연 내용 |
| --- | --- |
| 0:00–1:00 | 파일이 흩어지는 문제와 프로젝트 목표 |
| 1:00–2:30 | 로컬 구성, 승인 흐름, SQLite 역할 |
| 2:30–3:30 | 개발 진행사항과 강의 연계 범위 |
| 3:30–6:30 | 계획 미리보기 → 승인 → 충돌 처리 확인 → 이력 조회 → 복구 |
| 6:30–8:00 | PDF 페이지 근거 검색과 RAG 답변 흐름 |
| 8:00–9:00 | n8n 제안 결과와 테스트 결과 |
| 발표·시연 종료 후 | 질문·답변 |

## Docker부터 n8n까지 실습 순서

### 1. Docker로 Ollama 단독 실행

Docker Desktop을 실행한 뒤 프로젝트 폴더에서 아래를 실행합니다. 단독 컨테이너와 Compose는 같은 호스트 포트와 모델 볼륨을 사용합니다.

```bash
docker run -d --name qfo-ollama -p 127.0.0.1:11434:11434 \
  -v qfo-models:/root/.ollama ollama/ollama
docker exec qfo-ollama ollama pull gemma3:1b
docker exec qfo-ollama ollama run gemma3:1b "파일 정리를 한 문장으로 설명해줘"
docker stop qfo-ollama
docker rm qfo-ollama
```

### 2. Compose로 서비스 실행

```bash
mkdir -p demo/inbox demo/repository/수업
printf 'Docker 볼륨은 컨테이너를 교체해도 데이터를 보존합니다.\n' > demo/inbox/Docker노트.txt

docker compose up -d --build
docker compose exec ollama ollama pull gemma3:1b
docker compose exec ollama ollama pull bge-m3
curl -f http://127.0.0.1:8000/health
curl -f http://127.0.0.1:8000/suggestions
```

실제 폴더를 연결하려면 `ORGANIZER_INBOX`와 `ORGANIZER_REPOSITORY`에 서로 포함되지 않는 디렉터리의 절대 경로를 지정합니다. 시연에서는 제공된 `demo` 폴더를 사용합니다.

### 3. 로컬 LLM 분류와 승인

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python organizer.py --repository demo/repository plan demo/inbox --model gemma3:1b
.venv/bin/python organizer.py --repository demo/repository history
```

Windows에서는 `.venv\Scripts\python.exe`로 바꿔 실행합니다. 계획 화면에서 `y`를 입력하면 이동합니다. 복구 시에는 이력 번호를 사용해 같은 저장소에서 `undo <이력 번호>`를 실행합니다.

### 4. 강의 PDF에서 페이지 근거 검색

본문을 선택할 수 있는 강의 PDF 한두 개를 `demo/repository/수업`에 복사합니다.

```bash
.venv/bin/python organizer.py --repository demo/repository search "Docker 볼륨"
.venv/bin/python organizer.py --repository demo/repository search \
  "Docker 볼륨은 왜 사용해?" --embed-model bge-m3 --model gemma3:1b
```

두 번째 명령은 검색할 때마다 로컬 모델로 청크를 벡터화해 코사인 유사도 상위 3개를 고릅니다. 첫 실행의 시연 시간을 줄이려면 작은 저장소로 시작하세요. PDF는 페이지별 텍스트 추출을 사용하고 스캔본 OCR은 지원하지 않습니다. [Ollama 임베딩 API](https://docs.ollama.com/api/embed)

### 5. n8n에서 정리 제안 실행

```bash
printf '다음 정리 후보입니다.\n' > demo/inbox/시연메모.txt
docker compose --profile automation up -d
```

브라우저에서 `http://127.0.0.1:5678`을 열고 초기 계정을 설정합니다. **Import from File**에서 [워크플로 JSON](workflows/daily-suggestions.json)을 선택한 뒤 수동 실행합니다. **정리 제안 조회** 노드의 출력에서 파일명과 계획 경로를 확인합니다. 워크플로를 게시 또는 활성화하면 서울 시간으로 매일 오전 9시에 실행됩니다. 결과는 n8n 실행 이력에 남습니다. [n8n 가져오기 안내](https://docs.n8n.io/build/manage-workflows/export-and-import/)

```bash
docker compose --profile automation down
```
