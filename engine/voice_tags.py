# -*- coding: utf-8 -*-
"""Xử lý thẻ nghỉ [nghỉ 1.5s], thẻ cảm xúc [cười]/[thở dài]/[hắng giọng],
và đoạn tiếng Anh [en]...[/en] dùng chung cho toàn bộ xưởng video.
"""
import re

DEFAULT_PAUSE_S = 1.0
MAX_PAUSE_S = 10.0

PAUSE_RE = re.compile(r'\[\s*(?:nghỉ|nghi|pause)(?![^\W\d_])([^\]]*)\]', re.I)
_PAUSE_ARG_RE = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(ms|s|giây|giay|sec|seconds?)?\s*$', re.I)

EMOTION_MAP = {
    'cười': '[cười]',
    'cuoi': '[cười]',
    'thở dài': '[thở dài]',
    'tho dai': '[thở dài]',
    'hắng giọng': '[hắng giọng]',
    'hang giong': '[hắng giọng]',
}
EMOTION_RE = re.compile(r'\[\s*(cười|cuoi|thở dài|tho dai|hắng giọng|hang giong)\s*\]', re.I)
EN_TAG_RE = re.compile(r'\[en\](.*?)\[/en\]', re.I | re.S)

TOKEN_RE = re.compile(
    r'(\[en\].*?\[/en\]|\[\s*(?:nghỉ|nghi|pause)(?![^\W\d_])[^\]]*\]|\[\s*(?:cười|cuoi|thở dài|tho dai|hắng giọng|hang giong)\s*\])',
    re.I | re.S,
)

_EN_COMMON = {
    'the', 'is', 'are', 'was', 'were', 'am', 'be', 'been', 'in', 'on', 'at', 'to', 'of', 'for',
    'with', 'from', 'by', 'as', 'an', 'and', 'or', 'but', 'not', 'no', 'yes', 'my', 'your',
    'his', 'her', 'its', 'our', 'their', 'this', 'that', 'these', 'those', 'what', 'where',
    'when', 'why', 'who', 'which', 'how', 'have', 'has', 'had', 'do', 'does', 'did', 'can',
    'could', 'will', 'would', 'should', 'go', 'goes', 'went', 'like', 'likes', 'love', 'play',
    'read', 'write', 'speak', 'listen', 'hello', 'hi', 'bye', 'goodbye', 'please', 'thank',
    'thanks', 'good', 'bad', 'big', 'small', 'happy', 'sad', 'apple', 'banana', 'orange',
    'pencil', 'pen', 'book', 'ruler', 'school', 'teacher', 'student', 'friend', 'family',
    'birthday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
    'today', 'tomorrow', 'yesterday', 'morning', 'afternoon', 'evening', 'night', 'cat', 'dog',
    'bird', 'fish', 'red', 'blue', 'green', 'yellow', 'white', 'black', 'one', 'two', 'three',
    'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'name', 'old', 'year', 'years',
}
_NON_VI_ASCII_RE = re.compile(r'[fjwz]|(?:ee|oo|ea|ll|pp|ss|tt|ck|sh|th)|[bdfgklrsvx]\b', re.I)
_VI_DIACRITIC_RE = re.compile(r'[À-ỹĐđ]')


def parse_pause(arg):
    """Chuyển tham số sau 'nghỉ' thành số giây (chặn trần MAX_PAUSE_S). Sai cú pháp -> 0."""
    s = (arg or '').strip()
    if not s:
        return DEFAULT_PAUSE_S
    m = _PAUSE_ARG_RE.match(s)
    if not m:
        return 0.0
    val = float(m.group(1).replace(',', '.'))
    if (m.group(2) or '').lower() == 'ms':
        val /= 1000.0
    return min(max(val, 0.0), MAX_PAUSE_S)


def canonical_emotion(tag_text):
    inner = re.sub(r'\s+', ' ', tag_text.strip('[]').strip().lower())
    return EMOTION_MAP.get(inner, '')


def strip_emotion_tags(text):
    """Bỏ thẻ cảm xúc (dùng cho Edge-TTS vì Edge-TTS không hiểu thẻ cảm xúc VieNeu)."""
    if not text:
        return ''
    return re.sub(r'\s+', ' ', EMOTION_RE.sub(' ', text)).strip()


def strip_en_tags(text):
    """Mở ngoặc [en]...[/en] về chữ thường, giữ nguyên thẻ [nghỉ ...] và cảm xúc (khi tắt song ngữ)."""
    if not text:
        return ''
    t = EN_TAG_RE.sub(lambda m: m.group(1), text)
    return re.sub(r'\[/?en\]', '', t, flags=re.I)


def strip_display_tags(text):
    """Xóa thẻ [nghỉ ...] và cảm xúc, mở ngoặc [en]...[/en] để hiện chữ sạch trên màn hình/phụ đề."""
    if not text:
        return ''
    t = PAUSE_RE.sub(' ', text)
    t = EMOTION_RE.sub(' ', t)
    t = EN_TAG_RE.sub(lambda m: m.group(1), t)
    t = re.sub(r'\[/?en\]', '', t, flags=re.I)
    return re.sub(r'\s+', ' ', t).strip()


def _looks_english_word(w):
    lw = w.lower().strip(".,?!'\":;()-")
    if not lw or not lw.isascii() or not any(c.isalpha() for c in lw):
        return False
    if lw in _EN_COMMON:
        return True
    if len(lw) >= 3 and _NON_VI_ASCII_RE.search(lw):
        return True
    return False


def looks_english_phrase(text):
    """Kiểm tra cụm từ ngắn không dấu có phải tiếng Anh (dùng cho lựa chọn/câu hỏi IOE)."""
    s = (text or '').strip()
    if not s or _VI_DIACRITIC_RE.search(s):
        return False
    words = re.findall(r"[A-Za-z']+", s)
    if not words:
        return False
    hits = sum(1 for w in words if _looks_english_word(w))
    return hits >= 1 and (hits >= len(words) * 0.45 or '___' in s)


def _wrap_en_with_blanks(clause):
    """Bọc câu tiếng Anh trong [en]...[/en] và biến chỗ trống ___ thành khoảng nghỉ ngắn."""
    parts = re.split(r'_{2,}', clause)
    wrapped = []
    for i, part in enumerate(parts):
        seg = part.strip()
        if seg:
            wrapped.append(f'[en]{seg}[/en]')
        if i < len(parts) - 1:
            wrapped.append('[nghỉ 0.55s]')
    return ' '.join(wrapped)


def auto_tag_english(text):
    """Tự bọc câu hoặc từ tiếng Anh trong ngoặc kép thành [en]...[/en] mà không chạm vào câu tiếng Việt có dấu."""
    if not text:
        return ''
    out = []
    for tok in TOKEN_RE.split(text):
        if not tok:
            continue
        if TOKEN_RE.fullmatch(tok):
            out.append(tok)
            continue
        # Tách theo câu để tránh bọc nhầm câu tiếng Việt pha 1 từ mượn
        pieces = re.split(r'([.!?:;\n]+)', tok)
        rebuilt = []
        for pc in pieces:
            if not pc or re.fullmatch(r'[.!?:;\n]+', pc):
                rebuilt.append(pc)
                continue
            if not _VI_DIACRITIC_RE.search(pc):
                words = re.findall(r"[A-Za-z']+", pc)
                if (len(words) >= 2 or '___' in pc) and looks_english_phrase(pc):
                    rebuilt.append(_wrap_en_with_blanks(pc))
                    continue
            # Với câu tiếng Việt có dấu: chỉ bọc cụm tiếng Anh nằm trong dấu ngoặc kép "..."
            pc_quoted = re.sub(
                r'"([A-Za-z][A-Za-z0-9\s\'-]{1,40})"',
                lambda m: f'"[en]{m.group(1).strip()}[/en]"' if looks_english_phrase(m.group(1)) else m.group(0),
                pc,
            )
            rebuilt.append(pc_quoted)
        out.append(''.join(rebuilt))
    return ''.join(out)


def clean_preserving_tags(text, clean_vi_fn):
    """Chỉ chạy bộ chuẩn hóa tiếng Việt (phat_am.json, %...) lên phần tiếng Việt; giữ nguyên thẻ nghỉ/cảm xúc/[en]."""
    if not text:
        return ''
    out = []
    for tok in TOKEN_RE.split(text):
        if not tok:
            continue
        if EN_TAG_RE.fullmatch(tok):
            inner = EN_TAG_RE.fullmatch(tok).group(1).strip()
            if inner:
                out.append(f'[en]{inner}[/en]')
        elif PAUSE_RE.fullmatch(tok):
            m = PAUSE_RE.fullmatch(tok)
            sec = parse_pause(m.group(1))
            if sec > 0:
                out.append(f'[nghỉ {sec:g}s]')
        elif EMOTION_RE.fullmatch(tok):
            emo = canonical_emotion(tok)
            if emo:
                out.append(emo)
        else:
            cleaned = clean_vi_fn(tok)
            if cleaned:
                out.append(cleaned)
    return ' '.join(out).strip()


_BLANK_RE = re.compile(r'_{2,}')


def has_control_tags(text):
    return bool(text) and (
        PAUSE_RE.search(text) is not None
        or EN_TAG_RE.search(text) is not None
        or _BLANK_RE.search(text) is not None
    )


def needs_segmented_tts(texts, auto_en=False):
    if auto_en:
        return True
    return any(has_control_tags(t) for t in texts)


def parse_speech_plan(text, auto_en=False):
    """Chuyển chuỗi đã chuẩn hóa thành danh sách [('vi', s) | ('en', s) | ('pause', sec), ...]."""
    src = auto_tag_english(text) if auto_en else (text or '')
    plan = []

    def push_pause(sec):
        if sec <= 0:
            return
        if plan and plan[-1][0] == 'pause':
            plan[-1] = ('pause', min(MAX_PAUSE_S, plan[-1][1] + sec))
        else:
            plan.append(('pause', sec))

    def push_text(lang, s):
        s = re.sub(r'\s+', ' ', s or '').strip()
        if not s:
            return
        if not any(c.isalnum() for c in s):
            return
        if plan and plan[-1][0] == lang:
            plan[-1] = (lang, f'{plan[-1][1]} {s}')
        else:
            plan.append((lang, s))

    def push_with_blanks(lang, s, blank_sec=0.45):
        parts = _BLANK_RE.split(s or '')
        for idx, part in enumerate(parts):
            push_text(lang, part)
            if idx < len(parts) - 1:
                push_pause(blank_sec)

    vi_buf = []

    def flush_vi():
        if vi_buf:
            push_with_blanks('vi', ' '.join(vi_buf))
            vi_buf.clear()

    for tok in TOKEN_RE.split(src):
        if not tok:
            continue
        m_en = EN_TAG_RE.fullmatch(tok)
        if m_en:
            flush_vi()
            push_with_blanks('en', m_en.group(1))
            continue
        m_p = PAUSE_RE.fullmatch(tok)
        if m_p:
            flush_vi()
            push_pause(parse_pause(m_p.group(1)))
            continue
        if EMOTION_RE.fullmatch(tok):
            emo = canonical_emotion(tok)
            if emo:
                vi_buf.append(emo)
            continue
        vi_buf.append(tok)

    flush_vi()
    return plan
