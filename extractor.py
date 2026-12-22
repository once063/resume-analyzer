"""从 .txt / .pdf / .docx 中提取简历正文。"""
import os
import re
import zipfile
import xml.etree.ElementTree as ET

from pypdf import PdfReader

from config import ALLOWED_EXTENSIONS


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def clean_text(text):
    """统一换行、去掉行尾空格、压缩过多空行，保留用户后续手工校对的空间。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    cleaned = []
    blank_count = 0
    for line in lines:
        if line.strip() == "":
            blank_count += 1
            if blank_count > 1:
                continue
        else:
            blank_count = 0
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _decode_txt(path):
    with open(path, "rb") as f:
        raw = f.read()
    # 中文简历常见编码依次尝试
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_docx(path):
    """用标准库解析 .docx（本质是 zip 包，正文在 word/document.xml）。"""
    # Word 正文命名空间
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise ValueError("这不是有效的 Word 文档（缺少正文）。")
            xml_bytes = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise ValueError("这个 .docx 文件已损坏，无法读取。") from exc

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError("Word 文档内容无法解析。") from exc

    lines = []
    # 逐段提取：段落 <w:p> 之间换行，段内的文本片段 <w:t> 直接拼接
    for para in root.iter(W + "p"):
        parts = []
        for node in para.iter():
            if node.tag == W + "t":
                parts.append(node.text or "")
            elif node.tag == W + "tab":
                parts.append("\t")
            elif node.tag == W + "br":
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            lines.append(line)

    if not lines:
        raise ValueError("这份 Word 文档没有可提取的文字。")
    return "\n".join(lines)


def extract_text(path, filename):
    """返回简历纯文本；失败时抛出可读异常。"""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".txt":
        return clean_text(_decode_txt(path))
    if ext == ".pdf":
        reader = PdfReader(path)
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise ValueError("这份 PDF 已加密，无法读取文字。")
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
        text = "\n\n".join(pages)
        if not text.strip():
            raise ValueError("这份 PDF 没有可提取的文字，可能是扫描件图片。")
        return clean_text(text)
    if ext == ".docx":
        return clean_text(_extract_docx(path))
    raise ValueError("只支持 .txt、.pdf 或 .docx 文件。")
