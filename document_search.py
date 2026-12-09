"""문서 본문 추출과 통합 저장소의 키워드 검색."""
import re
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

TEXT_EXTENSIONS = {".txt", ".md", ".csv"}
OFFICE_EXTENSIONS = {".docx", ".pptx"}
MAX_CHARS_PER_FILE = 100_000


def read_passages(path):
    extension = path.suffix.lower()
    if extension == ".pdf":
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as error:
            raise ValueError("PDF를 읽으려면 pip install -r requirements.txt를 실행하세요.") from error
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                return
            remaining = MAX_CHARS_PER_FILE
            for page, content in enumerate(reader.pages, start=1):
                text = content.extract_text()[:remaining]
                yield from chunks(text, page)
                remaining -= len(text)
                if remaining <= 0:
                    break
        except PdfReadError as error:
            raise ValueError(f"PDF 읽기 실패 ({path.name})") from error
    elif extension in TEXT_EXTENSIONS:
        with path.open(encoding="utf-8-sig", errors="replace") as handle:
            yield from chunks(handle.read(MAX_CHARS_PER_FILE))
    elif extension in OFFICE_EXTENSIONS:
        yield from office_passages(path, extension)


def office_passages(path, extension):
    try:
        with ZipFile(path) as archive:
            if extension == ".docx":
                parts = [(None, "word/document.xml")]
            else:
                parts = sorted(
                    (int(match[1]), name) for name in archive.namelist()
                    if (match := re.fullmatch(r"ppt/slides/slide([0-9]+)\.xml", name))
                )
            remaining = MAX_CHARS_PER_FILE
            for page, name in parts:
                with archive.open(name) as handle:
                    data = handle.read(4_000_001)
                if len(data) > 4_000_000:
                    continue
                xml = ElementTree.fromstring(data)
                text = "\n".join(node.text for node in xml.iter()
                                 if node.tag.endswith("}t") and node.text)[:remaining]
                yield from chunks(text, page)
                remaining -= len(text)
                if remaining <= 0:
                    break
    except (BadZipFile, KeyError, ElementTree.ParseError, RuntimeError):
        return


def chunks(text, page=None):
    for number, start in enumerate(range(0, len(text), 600), start=1):
        passage = text[start:start + 800].strip()
        if passage:
            yield page, number, passage


def repository_passages(root):
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if (path.suffix.lower() not in TEXT_EXTENSIONS | OFFICE_EXTENSIONS | {".pdf"} or path.is_symlink()
                or path.resolve() != path or not path.is_file()
                or any(part.startswith(".") for part in relative.parts)):
            continue
        for page, number, passage in read_passages(path):
            yield str(relative), page, number, passage


def find_passages(root, query):
    terms = set(re.findall(r"[^\W_]+", query.casefold()))
    if not terms:
        return []
    ranked = []
    for path, page, number, passage in repository_passages(root):
        searchable = f"{path} {passage}".casefold()
        score = sum(term in searchable for term in terms)
        if score:
            ranked.append((score, path, page, number, passage))
    ranked.sort(key=lambda match: -match[0])
    return ranked[:3]


def search_documents(root, query):
    passages = find_passages(root, query)
    if not passages:
        print("일치하는 문서를 찾지 못했습니다.")
        return
    for index, (_, path, page, number, passage) in enumerate(passages, start=1):
        location = f"{page}페이지 · 청크 {number}" if page else f"청크 {number}"
        print(f"[{index}] {path} · {location}\n{passage}\n", flush=True)
