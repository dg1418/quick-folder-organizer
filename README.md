# 빠른폴더정리

Windows 탐색기에서 폴더를 우클릭하면 바로 아래 파일의 정리 계획을 볼 수 있습니다. AI가 파일명과 읽을 수 있는 본문을 참고해 분류하고, 사용자가 승인하면 파일을 통합 저장소로 옮깁니다. 이동 이력은 저장소 안의 SQLite에 기록합니다.

## 설계

```mermaid
flowchart LR
    A["Windows 탐색기 / Python CLI"] --> B["정리 계획"]
    C["기존 폴더와 문서 발췌"] --> B
    B <--> D["로컬 Ollama 또는 Gemini API"]
    B --> E["사용자 승인"]
    E --> F["통합 저장소로 이동"]
    F --> G["SQLite 이동 이력과 복구"]
    F --> H["키워드 검색"]
```

- AI 분류는 여러 파일을 함께 판단한 뒤 제안된 폴더를 다시 검토합니다. 기존 폴더의 대표 파일명과 TXT, MD, CSV, PDF, DOCX, PPTX의 본문 일부를 참고합니다.
- 분류 기준은 `classification-prompt.txt`에서 편집합니다. PDF는 텍스트 층이 있는 문서를 지원합니다.
- 정리 계획은 기존 폴더를 재사용하거나 새 폴더를 제안합니다. 같은 이름의 목적지 파일이 있으면 새 파일명에 번호를 붙입니다.

## Windows 실행

Python 3.10 이상에서 프로젝트 폴더를 열고 실행합니다. PDF 본문 추출용 의존성은 **우클릭 메뉴를 등록하는 것과 같은 Python**에 설치합니다.

```powershell
py -m pip install -r requirements.txt
```

### Gemini 분류

`organizer.py`가 있는 프로젝트 폴더의 `.env`에 Gemini API 키를 `AI_API`로 저장합니다. 기본 모델은 `gemini-3.1-flash-lite`이며, `AI_MODEL`로 바꿀 수 있습니다. Gemini를 선택하면 분류 기준, 폴더 이름, 파일명과 본문 일부가 Gemini API로 전송됩니다.

```powershell
py organizer.py windows-menu --model external
py organizer.py plan "C:\정리할폴더" --model external
```

### 로컬 Ollama 분류

Docker Desktop을 켜고 프로젝트 폴더에서 실행합니다.

```powershell
docker compose up -d ollama
docker compose exec ollama ollama pull gemma3:1b
py organizer.py windows-menu --model gemma3:1b
py organizer.py plan "C:\정리할폴더" --model gemma3:1b
docker compose down
```

두 모델을 같은 파일로 비교할 때는 첫 미리보기에서 이동을 취소한 뒤 다음 모델을 실행합니다.

### 저장소·이력·복구

기본 저장소는 사용자 홈 아래 `빠른폴더정리`입니다. 저장소를 바꾸려면 아래처럼 메뉴를 등록하고, 해당 저장소의 이력과 복구에도 같은 경로를 지정합니다.

```powershell
py organizer.py --repository "D:\파일정리" windows-menu --model external
py organizer.py --repository "D:\파일정리" history
py organizer.py --repository "D:\파일정리" undo 3
py organizer.py --repository "D:\파일정리" undo 1-41
py organizer.py --repository "D:\파일정리" search "정보처리기사"
py organizer.py windows-menu --remove
```

범위 복구는 양쪽 번호를 포함하며 최신 이동부터 처리합니다. 원래 위치에 같은 이름의 파일이 있거나 목적지 파일이 없으면 해당 항목을 건너뜁니다. 키워드 검색은 문서 경로와 맞는 본문 발췌를 표시합니다.

## 확인한 동작

| 항목 | 확인 내용 |
| --- | --- |
| Windows 우클릭 정리 | 탐색기에서 실행해 정리 계획을 확인하고 파일을 이동 |
| 범위 복구 | Windows에서 이동 기록 55~68번의 파일 14개를 원래 위치로 복구 |
| 로컬 모델 | Ollama의 `gemma3:1b` 응답과 실제 파일 미리보기 확인 |
| 외부 모델 | Gemini API의 합성 데이터 분류 응답 확인 |
| 승인 취소와 파일 충돌 | 임시 저장소에서 취소 시 원본 보존과 이름 충돌 처리 확인 |

발표 시연은 우클릭으로 계획 확인, 승인 후 저장소 확인, 이동 이력 조회, 범위 복구 순서로 진행합니다.
