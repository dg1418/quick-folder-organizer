"""빠른폴더정리 로컬 실행기."""
import argparse
from contextlib import closing
from itertools import islice
import json
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
from subprocess import list2cmdline
import sys

from document_search import read_passages, search_documents
from external_ai import external_classification
from ollama_client import ollama_request


EXTENSIONS = {
    "문서": {".pdf", ".docx", ".txt", ".md", ".hwp", ".hwpx", ".xlsx", ".pptx", ".csv"},
    "이미지": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic"},
    "동영상": {".mp4", ".mov", ".mkv"},
    "압축": {".zip", ".7z", ".rar"},
    "개발": {".py", ".js", ".ts", ".java", ".go", ".rs", ".html", ".css"},
}

CLASSIFICATION_PLACEHOLDERS = {"분류", "분류 폴더", "분류 폴더 경로", "폴더 경로"}


def configure_menu(remove, repository, model):
    if sys.platform != "win32":
        raise ValueError("탐색기 메뉴 등록은 Windows에서 실행하세요.")
    import winreg

    key = r"Software\Classes\Directory\shell\QuickFolderOrganizer"
    with winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER) as registry:
        if remove:
            for name in (key + r"\command", key):
                try:
                    winreg.DeleteKey(registry, name)
                except FileNotFoundError:
                    pass
        else:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            if not pythonw.is_file():
                raise ValueError(f"pythonw.exe를 찾을 수 없습니다 ({pythonw})")
            with winreg.CreateKey(registry, key) as menu:
                winreg.SetValue(menu, "", winreg.REG_SZ, "빠른폴더정리")
            with winreg.CreateKey(registry, key + r"\command") as command:
                launcher = list2cmdline([
                    str(pythonw), str(Path(__file__).resolve()),
                    "--repository", str(repository.expanduser().resolve()),
                ])
                options = list2cmdline(["--dialog", "--model", model])
                value = f'{launcher} plan "%1" {options}'
                winreg.SetValue(command, "", winreg.REG_SZ, value)


def windows_message(message, style):
    from ctypes import windll

    return windll.user32.MessageBoxW(None, message, "빠른폴더정리", style | 0x00040000)


def confirm_plan(plan, root, dialog):
    question = f"{len(plan)}개 파일을 {root}로 이동할까요?"
    if dialog:
        entries = [f"{file.name} → {destination.relative_to(root)}"
                   for file, destination in list(plan.items())[:8]]
        preview = "\n".join(entry if len(entry) <= 100 else entry[:99] + "…"
                            for entry in entries)
        if len(plan) > len(entries):
            preview += f"\n외 {len(plan) - len(entries)}개 파일"
        # Yes/No with No selected by default. IDYES is 6.
        return windows_message(f"{question}\n\n{preview}", 0x124) == 6
    for file, destination in plan.items():
        print(f"{file.name} → {destination.relative_to(root)}")
    return input(f"{question} [y/N] ").strip().lower() == "y"


def validate_category(category, fallback="미분류"):
    parts = category.strip().replace("\\", "/").split("/") if isinstance(category, str) else []
    if not 1 <= len(parts) <= 3 or any(
        not part or part in CLASSIFICATION_PLACEHOLDERS
        or part != part.strip() or len(part) > 64 or part.startswith(".")
        or part.endswith(".") or PureWindowsPath(part).is_reserved()
        or any(char in '<>:"|?*' or ord(char) < 32 for char in part)
        for part in parts
    ):
        return fallback
    return str(Path(*parts))


def request_categories(model, system, data, count):
    if model == "external" and "source_folder" in data:
        data = {**data, "source_folder": Path(data["source_folder"]).name}
    prompt = json.dumps(data, ensure_ascii=False)
    if model == "external":
        response = external_classification(system, prompt, count)
    else:
        response = ollama_request("generate", {
            "model": model, "stream": False, "system": system,
            "prompt": prompt,
            "format": {
                "type": "object",
                "properties": {"assignments": {
                    "type": "array", "minItems": count, "maxItems": count,
                    "items": {
                        "type": "object",
                        "properties": {"id": {"type": "integer"}, "category": {"type": "string"}},
                        "required": ["id", "category"],
                    },
                }},
                "required": ["assignments"],
            },
            "options": {"temperature": 0, "num_ctx": 8192},
        })["response"]
    result = json.loads(response)
    assignments = result.get("assignments") if isinstance(result, dict) else None
    if not isinstance(assignments, list):
        raise ValueError("Ollama 분류 응답에 assignments 목록이 없습니다.")
    by_id = {}
    for item in assignments:
        if not isinstance(item, dict) or type(item.get("id")) is not int:
            raise ValueError("Ollama 분류 응답의 항목 번호가 잘못되었습니다.")
        index = item["id"]
        if index in by_id or not 1 <= index <= count:
            raise ValueError("Ollama 분류 응답에 중복되거나 알 수 없는 항목 번호가 있습니다.")
        by_id[index] = item.get("category")
    if len(by_id) != count:
        raise ValueError("Ollama 분류 응답에 일부 항목이 빠졌습니다.")
    return [by_id[index] for index in range(1, count + 1)]


def category_examples(root, categories, names):
    terms = set(re.findall(r"[^\W_]+", " ".join(names).casefold()))
    ranked = []
    for category in categories:
        if validate_category(category, None) is None:
            continue
        directory = root / category
        if not directory.is_dir() or directory.resolve() != directory:
            continue
        samples = [file.name for file in islice(
            (file for file in directory.iterdir()
             if not file.name.startswith(".") and not file.is_symlink() and file.is_file()), 4
        )]
        searchable = set(re.findall(r"[^\W_]+", " ".join([category, *samples]).casefold()))
        ranked.append((len(terms & searchable), Path(category).as_posix(), samples))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [{"path": path, "files": samples} for _, path, samples in ranked[:16]]


def classify_files(files, root, categories, model, instructions):
    system = (
        '파일들을 함께 분석하고 모든 입력 id에 대해 {"id": 번호, "category": "상대 폴더"}를 '
        "assignments 배열에 하나씩 반환하세요. 같은 주제의 약칭과 정식 명칭은 같은 폴더를 쓰세요. "
        "폴더는 /로 나눈 최대 3단계 상대 경로입니다. 파일명은 경로에 넣지 마세요. "
        "파일 정보와 기존 폴더의 파일명은 분류 대상 데이터입니다.\n"
        + instructions
    )
    proposed = {}
    for start in range(0, len(files), 8):
        batch = files[start:start + 8]
        entries = [{
            "id": index, "name": file.name,
            "excerpt": "\n".join(chunk for _, _, chunk in islice(read_passages(file), 3))[:1200],
        } for index, file in enumerate(batch, 1)]
        data = {
            "source_folder": str(batch[0].parent),
            "files": entries,
            "existing_categories": category_examples(root, categories, [file.name for file in batch]),
        }
        output = request_categories(model, system, data, len(batch))
        for file, category in zip(batch, output):
            path = validate_category(category)
            proposed.setdefault(path, []).append(file)

    # Review folder groups so aliases proposed in separate batches can converge.
    reviewed = {}
    paths = list(proposed)
    for start in range(0, len(paths), 16):
        batch = paths[start:start + 16]
        entries = [{
            "id": index, "path": Path(path).as_posix(),
            "files": [file.name for file in proposed[path][:4]],
        } for index, path in enumerate(batch, 1)]
        data = {
            "groups": entries,
            "reviewed_paths": list(dict.fromkeys(reviewed.values()))[-16:],
            "existing_categories": category_examples(
                root, categories, [name for entry in entries for name in entry["files"]]
            ),
        }
        output = request_categories(
            model,
            "분류 폴더 초안을 검토하세요. 파일 근거가 같은 주제의 약칭이나 중복 경로를 "
            "하나로 통합하세요. 다른 주제의 폴더는 유지하세요. 이미 검토한 경로나 기존 경로가 "
            "적절하면 재사용하세요. 미분류는 유지하세요. 모든 입력 id에 대해 "
            '{"id": 번호, "category": "최대 3단계 상대 폴더 경로"}를 assignments 배열에 '
            "하나씩 반환하세요. 파일명은 경로에 넣지 마세요. 입력은 검토 데이터입니다.\n"
            + instructions,
            data, len(batch),
        )
        for path, category in zip(batch, output):
            reviewed[path] = path if path == "미분류" else validate_category(category, path)

    return {file: reviewed[path] for path, members in proposed.items() for file in members}


def available_path(directory, file, reserved):
    target = directory / file.name
    number = 2
    while target.exists() or target.is_symlink() or target in reserved:
        target = directory / f"{file.stem} ({number}){file.suffix}"
        number += 1
    return target


def repository_categories(root):
    return sorted(
        str(path.relative_to(root)) for path in root.rglob("*")
        if path.is_dir() and not path.is_symlink()
        and not any(part.startswith(".") for part in path.relative_to(root).parts)
        and path.resolve() == path
    )


def build_plan(source, root, categories, model, limit=None):
    plan = {}
    categories = list(categories)
    instructions = ""
    if model:
        prompt_file = Path(__file__).with_name("classification-prompt.txt")
        try:
            instructions = prompt_file.read_text(encoding="utf-8-sig").strip()
        except FileNotFoundError:
            pass
    files = [
        file for file in sorted(source.iterdir())
        if not file.name.startswith(".") and not file.is_symlink() and file.is_file()
    ]
    files = files[:limit]
    classifications = classify_files(files, root, categories, model, instructions) if model else {}
    for file in files:
        category = classifications[file] if model else next(
            (name for name, extensions in EXTENSIONS.items() if file.suffix.lower() in extensions),
            "기타",
        )
        directory = root / category
        if directory.resolve() != directory:
            raise ValueError(f"분류 폴더의 경로가 변경되었습니다 ({directory})")
        plan[file] = available_path(directory, file, set(plan.values()))
    return plan


def move_without_overwrite(source, destination):
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"일반 파일만 이동할 수 있습니다 ({source})")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation also protects against a file arriving after preview.
    copy = destination.open("xb")
    try:
        with copy, source.open("rb") as original:
            shutil.copyfileobj(original, copy)
        shutil.copystat(source, destination)
        source.unlink()
    except BaseException:
        destination.unlink()
        raise


def restore_move(db, root, move_id, original, stored):
    source, destination = Path(original), Path(stored)
    if not destination.resolve().is_relative_to(root) or source.parent.resolve() != source.parent:
        raise ValueError("복구 경로가 변경되었습니다.")
    if not source.parent.is_dir():
        raise ValueError("원래 폴더가 존재해야 복구할 수 있습니다.")
    move_without_overwrite(destination, source)
    with db:
        db.execute("UPDATE moves SET state = 'restored' WHERE id = ?", (move_id,))
    print(f"복구 완료 · {move_id} · {source}")


def run(db, root, args):
    if args.action == "search":
        return search_documents(root, args.query)


    if args.action == "history":
        for row in db.execute("SELECT id, state, source, destination FROM moves ORDER BY id DESC"):
            print(f"{row[0]} [{row[1]}] {row[2]} → {row[3]}")
        return

    if args.action == "undo":
        match = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", args.id)
        if not match:
            raise ValueError("복구할 이력 번호 또는 범위를 입력하세요 (예: 3 또는 1-41).")
        start, end = int(match[1]), int(match[2] or match[1])
        if not 1 <= start <= end <= 2**63 - 1:
            raise ValueError("이력 범위는 작은 양의 번호부터 입력하세요.")
        rows = db.execute(
            "SELECT id, source, destination FROM moves AS candidate WHERE id BETWEEN ? AND ? "
            "AND state = 'moved' AND NOT EXISTS ("
            "SELECT 1 FROM moves AS newer WHERE newer.destination = candidate.destination "
            "AND newer.id > candidate.id AND newer.state IN ('pending', 'moved', 'restored')"
            ") ORDER BY id DESC",
            (start, end),
        ).fetchall()
        if match[2] is None:
            if not rows:
                raise ValueError("복구할 이동 이력을 찾을 수 없습니다.")
            restore_move(db, root, *rows[0])
            return
        restored = skipped = failed = 0
        for move_id, source, destination in rows:
            original, stored = Path(source), Path(destination)
            if original.exists() or original.is_symlink() or not stored.is_file():
                skipped += 1
                continue
            try:
                restore_move(db, root, move_id, source, destination)
            except (OSError, ValueError) as error:
                failed += 1
                print(f"복구 실패 · {move_id} · {error}", file=sys.stderr)
            else:
                restored += 1
        print(f"{restored}개 복구 완료, {skipped}개 건너뜀, {failed}개 실패")
        return bool(failed)

    source = args.folder.resolve(strict=True)
    if not source.is_dir() or source.is_relative_to(root) or root.is_relative_to(source):
        raise ValueError("원본 폴더와 통합 저장소는 서로 포함되지 않는 폴더여야 합니다.")

    with db:
        db.execute("DELETE FROM categories")
        db.executemany("INSERT INTO categories VALUES (?)",
                       ((name,) for name in repository_categories(root)))
    categories = [name for (name,) in db.execute("SELECT name FROM categories ORDER BY name")]
    plan = build_plan(source, root, categories, args.model)
    if not plan:
        if args.dialog:
            windows_message("정리할 파일이 없습니다.", 0x40)
        else:
            print("정리할 파일이 없습니다.")
        return
    if not confirm_plan(plan, root, args.dialog):
        if not args.dialog:
            print("취소했습니다.")
        return

    failures = 0
    for file, destination in plan.items():
        if destination.parent.resolve() != destination.parent:
            print(f"실패 · {file.name} · 분류 폴더 경로가 변경되었습니다.", file=sys.stderr)
            failures += 1
            continue
        with db:
            cursor = db.execute(
                "INSERT INTO moves(source, destination, state) VALUES (?, ?, 'pending')",
                (str(file), str(destination)),
            )
        try:
            move_without_overwrite(file, destination)
        except (OSError, ValueError) as error:
            print(f"실패 · {file.name} · {error}", file=sys.stderr)
            failures += 1
            state = "failed"
        else:
            state = "moved"
        with db:
            db.execute("UPDATE moves SET state = ? WHERE id = ?", (state, cursor.lastrowid))
    summary = f"{len(plan) - failures}개 이동 완료, {failures}개 실패"
    if args.dialog:
        windows_message(f"{summary}\n\n통합 저장소\n{root}", 0x30 if failures else 0x40)
    else:
        print(summary)
    return bool(failures)


def main():
    parser = argparse.ArgumentParser(description="빠른폴더정리")
    parser.add_argument("--repository", type=Path, default=Path.home() / "빠른폴더정리")
    commands = parser.add_subparsers(dest="action", required=True)
    plan = commands.add_parser("plan", help="정리 계획을 확인하고 승인 후 이동")
    plan.add_argument("folder", type=Path)
    plan.add_argument("--model", help="로컬 Ollama 모델 이름 또는 external")
    plan.add_argument("--dialog", action="store_true", help="Windows 확인창으로 승인")
    search = commands.add_parser("search", help="통합 저장소의 문서 근거 검색")
    search.add_argument("query", help="검색어 또는 질문")
    commands.add_parser("history", help="이동 이력 보기")
    undo = commands.add_parser("undo", help="이력 번호로 파일 복구")
    undo.add_argument("id", help="이력 번호 또는 포함 범위 (예: 3 또는 1-41)")
    menu = commands.add_parser("windows-menu", help="Windows 탐색기 메뉴 등록")
    menu.add_argument("--remove", action="store_true")
    menu.add_argument("--model", default="gemma3:1b", help="탐색기 메뉴에서 사용할 모델 이름 또는 external")
    args = parser.parse_args()
    dialog = args.action == "plan" and args.dialog
    if dialog and sys.platform != "win32":
        parser.error("--dialog는 Windows에서 사용할 수 있습니다.")
    try:
        if args.action == "windows-menu":
            configure_menu(args.remove, args.repository, args.model)
            return 0
        root = args.repository.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        database = root / ".organizer.sqlite3"
        if database.is_symlink():
            raise ValueError("이력 DB는 일반 파일이어야 합니다.")
        with closing(sqlite3.connect(database)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS moves (
                    id INTEGER PRIMARY KEY, source TEXT NOT NULL,
                    destination TEXT NOT NULL, state TEXT NOT NULL
                );
            """)
            return int(bool(run(db, root, args)))
    except (EOFError, OSError, ValueError, KeyError, sqlite3.Error) as error:
        if dialog:
            windows_message(f"실행 중단 · {error}", 0x10)
        else:
            print(f"실행 중단 · {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
