import io
import os
import json
import re
from datetime import datetime
from typing import Dict, Optional, Tuple

import httpx
import fitz  # PyMuPDF
from PIL import Image
import pytesseract
import unicodedata

from django.conf import settings

 # No global JSON schema/regex legacy used; extraction is LLM-first.
def normalize_ocr_text(text: str) -> str:
    """Normalize noisy OCR text to help LLMs without extracting fields.
    - Unicode normalize (NFKC)
    - De-hyphenate line breaks ("-\n")
    - Collapse sequences of letters separated by single spaces: "B i l l i n g" -> "Billing"
    - Collapse excessive whitespace
    """
    if not text:
        return text
    t = unicodedata.normalize('NFKC', text)
    # Join hyphenated line breaks
    t = t.replace("-\n", "")
    # Merge spaced letters and digits: runs like "A b c d" or "1 2 3 4" -> remove inner spaces
    def _merge_spaced_alnum(m: re.Match) -> str:
        return m.group(0).replace(" ", "")
    t = re.sub(r"(?:\b(?:[A-Za-z0-9])(?:\s+[A-Za-z0-9]){2,}\b)", _merge_spaced_alnum, t)
    # Unify split keywords like "Statem ent" -> "Statement", "T otal" -> "Total"
    def _unify_keywords(txt: str) -> str:
        keywords = [
            'Statement', 'Total', 'Amount', 'Payable', 'Due', 'Date', 'Invoice',
            'Billing', 'Account', 'Number', 'Autopay', 'Summary', 'Charges', 'Pay', 'By'
        ]
        for kw in keywords:
            # Build a pattern allowing arbitrary whitespace between letters of the keyword
            letters = list(kw)
            pat = r"\b" + r"\s*".join(map(re.escape, letters)) + r"\b"
            txt = re.sub(pat, kw, txt, flags=re.IGNORECASE)
        # Special case common phrase "Pay by"
        txt = re.sub(r"\bP\s*a\s*y\s*\s*b\s*y\b", "Pay by", txt, flags=re.IGNORECASE)
        return txt
    t = _unify_keywords(t)
    # Also fix cases where there are spaces inside longer words intermittently
    t = re.sub(r"(?<=\w)\s+(?=\w)", " ", t)  # reduce odd spacing
    # Collapse multiple spaces
    t = re.sub(r"[ \t]+", " ", t)
    return t
def _is_informative_text(t: str) -> bool:
    if not t:
        return False
    s = t.strip()
    if len(s) < 50:
        return False
    alnum = sum(ch.isalnum() for ch in s)
    return (alnum / max(1, len(s))) >= 0.15


def _tess_config() -> str:
    langs = os.getenv('TESSERACT_LANGS', 'eng')
    # --oem 1: LSTM only; --psm 6: assume a uniform block of text
    return f"-l {langs} --oem 1 --psm 6"



def build_hints(text: str, limit: int = 12) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    keys = ['invoice', 'bill', 'account', 'reference', 'inv', 'ref', 'no', '#', 'due', 'amount', 'total']
    picked = []
    for i, ln in enumerate(lines):
        low = ln.lower()
        if any(k in low for k in keys):
            prev = lines[i-1] if i > 0 else ''
            nxt = lines[i+1] if i + 1 < len(lines) else ''
            chunk = " | ".join([s for s in [prev, ln, nxt] if s])
            picked.append(chunk)
            if len(picked) >= limit:
                break
    return "\n".join(picked)


def extract_candidate_ids(text: str, limit: int = 5) -> list[str]:
    """Extract plausible identifier candidates from lines containing labels like
    'invoice', 'account', 'reference'. This does NOT assign the value; it's only
    provided to the LLM as hints to choose from.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    keys = ['invoice', 'account', 'reference', 'ref', 'inv', 'bill']
    cands: list[str] = []
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in keys):
            # Pull alphanumeric tokens of reasonable length
            tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{4,20}", ln)
            for t in tokens:
                tt = t.strip('-')
                if 5 <= len(tt) <= 20 and tt not in cands:
                    cands.append(tt)
                    if len(cands) >= limit:
                        return cands
    return cands


def extract_label_value_candidates(text: str, limit: int = 20) -> list[str]:
    lines = [ln.rstrip() for ln in text.splitlines()]
    pairs: list[str] = []
    i = 0
    while i < len(lines) and len(pairs) < limit:
        ln = lines[i]
        if ":" in ln:
            parts = ln.split(":", 1)
            key = parts[0].strip()
            val = parts[1].strip()
            # If value is empty, try next line as the value
            if not val and i + 1 < len(lines):
                nxt = lines[i+1].strip()
                if nxt:
                    val = nxt
                    i += 1
            if key and val:
                pairs.append(f"{key}: {val}")
        i += 1
    return pairs


def detect_domain(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ["airtel", "jio", "vodafone", "comcast", "xfinity", "verizon", "att"]):
        return "telecom"
    if any(k in low for k in ["power", "electric", "water", "gas", "utility"]):
        return "utility"
    return "generic"

SYSTEM_PROMPT = (
    "Extract exactly four fields from the provided invoice/bill text and return a single JSON object "
    "with only these keys: invoice_date, invoice_number, amount, due_date (no other keys). If a field is unknown, set it to null. "
    "Synonyms: invoice_date may appear as Billing Date, Bill Date, Statement Date; due_date may appear as Due Date, Payment Due, Pay by, Autopay date; amount is the Total Amount Due/Payable; invoice_number may be Invoice No/# or a vendor-specific ID (for telecom/utility like Airtel/Comcast use Account Number or named ID if no explicit invoice number). "
    "Be robust to OCR artifacts and spacing. Output strictly one JSON object with exactly these four keys."
)


SECOND_PASS_PROMPT = (
    "You will be given the original invoice text and a partial extraction result where some fields are null.\n"
    "Try to fill only the missing fields using sensible synonyms and context.\n"
    "- invoice_date: billing date, invoice date, bill date, statement date.\n"
    "- due_date: due date, pay by, autopay date, payment due.\n"
    "- amount: total amount due/payable. Return digits+decimal only.\n"
    "- invoice_number: invoice #/no/id; if telecom/utility (e.g., Airtel, Comcast) and no invoice id present, use the account number or vendor-specific ID (e.g., Airtel Black ID).\n"
    "Return strictly JSON with keys invoice_date, invoice_number, amount, due_date. Keep fields that are not asked to change as they were (null if unknown).\n"
)

def build_focus_text(text: str, window: int = 2, limit_lines: int = 140) -> str:
    """Build a compact, high-signal subset of the text around invoice-related keywords
    and numeric patterns to reduce prompt size while preserving relevant info.
    """
    lines = [ln.rstrip("\n") for ln in text.splitlines()]
    keys = [
        'invoice', 'invoice no', 'invoice #', 'bill', 'bill date', 'bill no', 'billing', 'statement',
        'statement date', 'date', 'due', 'due date', 'amount', 'total', 'total amount due', 'total amount payable',
        'payable', 'account', 'account number', 'id', 'number', 'no', 'autopay', 'pay by'
    ]
    picked_idx: set[int] = set()
    for i, ln in enumerate(lines):
        low = ln.lower()
        has_key = any(k in low for k in keys)
        has_money = bool(re.search(r"[₹$€£]|\btotal amount(?: due| payable)?\b|\bamount(?: due| payable)?\b", low))
        has_date = bool(re.search(r"\b\d{1,2}[\-/\.][A-Za-z]{3,}|\b\d{1,2}[\-/\.]\d{1,2}[\-/\.]\d{2,4}|\b[A-Za-z]{3,}\s+\d{1,2},?\s+\d{2,4}", ln))
        long_digits = bool(re.search(r"\b\d{6,}\b", ln))
        if has_key or has_money or has_date or long_digits:
            for j in range(max(0, i - window), min(len(lines), i + window + 1)):
                picked_idx.add(j)
        if len(picked_idx) >= limit_lines:
            break
    if not picked_idx:
        # Fallback to the first N lines if nothing matched
        return "\n".join(lines[:min(limit_lines, len(lines))])
    ordered = [lines[i] for i in sorted(picked_idx)]
    return "\n".join(ordered)

def call_ollama(prompt: str) -> Optional[Dict]:
    url = f"{settings.OLLAMA_BASE_URL}/api/generate"
    # Reduce the amount of text we send to the model to avoid timeouts
    focus_text = build_focus_text(prompt)
    hints = build_hints(focus_text)
    candidates = extract_candidate_ids(focus_text)
    label_values = extract_label_value_candidates(focus_text)
    domain = detect_domain(focus_text)
    payload = {
        "model": settings.OLLAMA_MODEL,
        "prompt": (
            f"{SYSTEM_PROMPT}\n\nDomain: {domain}.\n"
            f"Helpful context lines:\n{hints}\n\n"
            f"Identifier candidates: {candidates}\n"
            f"Label/value candidates: {label_values}\n\n"
            f"Text between triple backticks:\n```\n{focus_text}\n```\n"
        ),
        "format": "json",
        "stream": False,
        "options": {"temperature": 0, "top_p": 0.2, "num_predict": 256},
    }
    try:
        with httpx.Client(timeout=110) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data.get('response', '').strip()
            # Parse JSON from model response
            parsed = json.loads(extract_json(text) or '{}')
            if not parsed:
                # Retry with a simplified prompt if empty
                simple_payload = {
                    "model": settings.OLLAMA_MODEL,
                    "prompt": (
                        f"{SYSTEM_PROMPT}\n\nText between backticks:\n```\n{focus_text}\n```\n"
                    ),
                    "format": "json",
                    "stream": False,
                    "options": {"temperature": 0, "top_p": 0.2, "num_predict": 256},
                }
                resp2 = client.post(url, json=simple_payload)
                resp2.raise_for_status()
                data2 = resp2.json()
                text2 = data2.get('response', '').strip()
                return json.loads(extract_json(text2) or '{}')
            return parsed
    except Exception:
        return None

def call_ollama_json(prompt: str, num_predict: int = 256, timeout: int = 90) -> Optional[Dict]:
    """Call Ollama with a provided prompt expecting strict JSON output.
    Returns parsed dict or None on failure.
    """
    url = f"{settings.OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": settings.OLLAMA_MODEL,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {"temperature": 0, "top_p": 0.2, "num_predict": num_predict},
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = (data.get("response") or "").strip()
            return json.loads(extract_json(text) or "{}")
    except Exception:
        return None

def call_ollama_single(field: str, minimal_text: str, domain: str) -> Optional[str]:
    """Ask model for a single field only; returns the raw string or None."""
    url = f"{settings.OLLAMA_BASE_URL}/api/generate"
    extras = ""
    if field == 'amount':
        # Surface prioritized amount lines and numeric candidates to steer the model
        lines = [ln.rstrip() for ln in minimal_text.splitlines()]
        # Cut context at the first occurrence of 'This Month' to focus on front-page header
        cutoff = None
        for i, ln in enumerate(lines):
            if re.search(r"this month", ln, re.IGNORECASE):
                cutoff = i
                break
        head = lines[:cutoff] if cutoff is not None else lines
        amount_lines = []
        for ln in head:
            if re.search(r"(total\s+amount\s+(?:payable|due)|amount\s+(?:due|payable))", ln, re.IGNORECASE) and not re.search(r"after\s+due\s+date", ln, re.IGNORECASE):
                amount_lines.append(ln.strip())
        # Fallback: allow a standalone Total with currency on header if nothing found
        if not amount_lines:
            for ln in head:
                if re.search(r"^\s*total\b.*[₹$€£]", ln, re.IGNORECASE):
                    amount_lines.append(ln.strip())
        nums = []
        for ln in amount_lines:
            for m in re.findall(r"[-+]?[0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?", ln):
                if m not in nums:
                    nums.append(m)
        extras = (
            "\nUse the front-page total only: prefer lines with 'Total Amount Payable' or 'Total Amount Due'. "
            "Ignore 'Amount after Due Date' and per-service totals. Return numeric only (e.g., 1413.64) without currency/commas.\n"
            f"Amount candidate lines: {amount_lines}\n"
            f"Numeric candidates: {nums}\n"
        )
        # Narrow the text we send to the model to only the relevant amount lines
        amount_context = "\n".join(amount_lines[:5]) or "\n".join(head[:10])
    elif field == 'invoice_number':
        # Provide identifier lines and token candidates including Bill No/Invoice No/Account/Airtel Black ID
        id_lines = []
        for ln in minimal_text.splitlines():
            if re.search(r"(invoice\s*(no|#)|bill\s*(no|number)|account\s*(no|number)|airtel\s*black\s*id)", ln, re.IGNORECASE):
                id_lines.append(ln.strip())
        ids = []
        for ln in id_lines:
            for m in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{5,24}", ln):
                mm = m.strip('-')
                if 6 <= len(mm) <= 24 and mm not in ids:
                    ids.append(mm)
        extras = (
            "\nIf 'Invoice No' or 'Bill No' exists, prefer that as invoice_number. If not, and it's telecom, "
            "you may use 'Account Number' or vendor-specific ID (e.g., 'Airtel Black ID'). Return as a string.\n"
            f"Identifier lines: {id_lines}\n"
            f"Identifier candidates: {ids}\n"
        )
    # Choose context for the field
    context_text = amount_context if field == 'amount' else minimal_text
    prompt = (
        "Return a single JSON object with exactly one key and no others.\n"
        f"Key: {field}. If unknown, set null.\n"
        "Rules: invoice_date = Billing/Invoice/Bill/Statement Date; due_date = Due/Pay by/Autopay date; "
        "amount = Total Amount Due/Payable (digits+optional decimal only); invoice_number = Invoice No/# or vendor-specific ID (e.g., Airtel Black ID/Account Number if no explicit invoice number).\n"
        "Respond with JSON only. Example for amount: {\"amount\": \"1413.64\"}. Example for invoice_number: {\"invoice_number\": \"ABC123\"}.\n"
        f"{extras}\n"
        f"Domain: {domain}.\n"
        f"Text between backticks:\n```\n{context_text}\n```\n"
    )
    payload = {
        "model": settings.OLLAMA_MODEL,
        "prompt": prompt,
        # Avoid strict JSON mode for single-field queries; we'll parse braces or numbers
        "stream": False,
        "options": {"temperature": 0, "top_p": 0.2, "num_predict": 256},
    }
    try:
        with httpx.Client(timeout=110) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()
            raw = (data.get('response', '') or '').strip()
            # Try object extraction first
            js_raw = json.loads(extract_json(raw) or '{}')
            js = { (k.lower() if isinstance(k, str) else k): v for k, v in (js_raw.items() if isinstance(js_raw, dict) else []) }
            val = js.get(field.lower())
            if isinstance(val, str):
                return val.strip()
            if isinstance(val, (int, float)):
                # Convert numeric to normalized string
                s = ("%.2f" % float(val)).rstrip('0').rstrip('.')
                return s
            # If not found, attempt to parse the entire response as JSON primitive
            try:
                any_json = json.loads(raw)
                if isinstance(any_json, (int, float)):
                    s = ("%.2f" % float(any_json)).rstrip('0').rstrip('.')
                    return s
                if isinstance(any_json, str):
                    return any_json.strip()
            except Exception:
                pass
            # As a last resort, try to extract a numeric token from the response
            if field == 'amount':
                m = re.search(r"[-+]?[0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?", raw)
                if m:
                    cand = m.group(0)
                    cleaned = re.sub(r"[^0-9.\-]", "", cand)
                    try:
                        n = float(cleaned)
                        return ("%.2f" % n).rstrip('0').rstrip('.')
                    except Exception:
                        return cleaned
            return None
    except Exception:
        return None

def call_gemini(prompt: str) -> Optional[Dict]:
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return None
    # Minimal generic call via Google Generative Language API (text-only)
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"
    try:
        with httpx.Client(timeout=60) as client:
            resp = client.post(url, params={"key": api_key}, json={
                "contents": [{"parts": [{"text": f"{SYSTEM_PROMPT}\n\nText:\n{prompt}\n\nJSON:"}]}]
            })
            resp.raise_for_status()
            out = resp.json()
            text = out.get('candidates', [{}])[0].get('content', {}).get('parts', [{}])[0].get('text', '')
            return json.loads(extract_json(text) or '{}')
    except Exception:
        return None


def extract_json(text: str) -> str:
    # Try to find JSON object
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        return m.group(0)
    return '{}'  # fallback


def parse_datestr(s: str) -> Optional[str]:
    try:
        # Try common formats
        for fmt in (
            "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d",
            # 2-digit year variants
            "%m/%d/%y", "%d/%m/%y", "%m-%d-%y", "%d-%m-%y", "%d.%m.%y",
            # Month name formats
            "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y", "%d.%b.%Y", "%d.%B.%Y",
            "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
        ):
            try:
                return datetime.strptime(s, fmt).date().isoformat()
            except Exception:
                pass
        # If already YYYY-MM-DD-like
        m = re.match(r"(\d{4})[\-/\.](\d{1,2})[\-/\.](\d{1,2})", s)
        if m:
            y, mo, d = m.groups()
            return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
    except Exception:
        pass
    return None


 # No legacy extraction merge; results come from LLM calls and targeted fallback.


def pdf_or_image_to_text(content: bytes, filename: str) -> Tuple[str, str]:
    """Return (text, mimetype_hint)."""
    name = filename.lower()
    mime = 'application/pdf' if name.endswith('.pdf') else 'image'

    if name.endswith('.pdf'):
        try:
            doc = fitz.open(stream=content, filetype='pdf')
            page_texts = []
            # Pass 1: per-page direct text and OCR only pages that look uninformative
            for page in doc:
                t = (page.get_text() or "")
                if not _is_informative_text(t):
                    pix = page.get_pixmap(dpi=300)
                    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    t = pytesseract.image_to_string(img, config=_tess_config())
                page_texts.append(t)
            text_combined = "\n".join(page_texts)
            if len(text_combined.strip()) < 50:
                # Full OCR pass as a fallback (some PDFs give glyph text but not content)
                page_texts = []
                for page in doc:
                    pix = page.get_pixmap(dpi=300)
                    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    t = pytesseract.image_to_string(img, config=_tess_config())
                    page_texts.append(t)
                text_combined = "\n".join(page_texts)
            # If still too small, try higher DPI
            if len(text_combined.strip()) < 50:
                page_texts = []
                for page in doc:
                    pix = page.get_pixmap(dpi=400)
                    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    t = pytesseract.image_to_string(img, config=_tess_config())
                    page_texts.append(t)
                text_combined = "\n".join(page_texts)
            return (normalize_ocr_text(text_combined), mime)
        except Exception:
            pass
    # Fallback: treat as image
    try:
        img = Image.open(io.BytesIO(content)).convert('RGB')
        t = pytesseract.image_to_string(img, config=_tess_config())
        return (normalize_ocr_text(t), mime)
    except Exception:
        return ('', mime)


def extract_fields_with_llm(text: str) -> Tuple[Dict, str]:
    # Try Ollama first
    res = call_ollama(text)
    model_used = settings.OLLAMA_MODEL if res else None
    if not res:
        res = call_gemini(text)
        model_used = 'gemini' if res else None
    if not res:
        res = {}
    # Enforce only expected keys
    allowed = {'invoice_date', 'invoice_number', 'amount', 'due_date'}
    res = {k: res.get(k) for k in allowed}
    # Clean values
    for k in ['invoice_date', 'invoice_number', 'amount', 'due_date']:
        v = res.get(k)
        if isinstance(v, str):
            res[k] = v.strip()
        elif v is None:
            res[k] = None
        else:
            res[k] = str(v)
    # Normalize dates to ISO when possible (formatting only; values still come from LLM)
    for k in ['invoice_date', 'due_date']:
        v = res.get(k)
        if isinstance(v, str) and v:
            iso = parse_datestr(v)
            if iso:
                res[k] = iso
    # Normalize amount to numeric string (strip currency symbols/commas)
    v = res.get('amount')
    if isinstance(v, str) and v:
        # Keep digits, optional minus, and decimal point
        cleaned = re.sub(r"[^0-9.\-]", "", v)
        # Remove leading zeros unless number is like 0.xx
        try:
            if cleaned and cleaned not in ("-", ".", "-."):
                # Convert to float and back to string to normalize
                num = float(cleaned)
                # Avoid scientific notation; keep up to 2 decimals if present
                cleaned = ("%.2f" % num).rstrip('0').rstrip('.')
        except Exception:
            pass
        res['amount'] = cleaned or v
    # Second pass with synonyms if any field is missing
    if any(res.get(k) in (None, "") for k in ['invoice_date', 'invoice_number', 'amount', 'due_date']):
        missing_keys = [k for k in ['invoice_date', 'invoice_number', 'amount', 'due_date'] if not res.get(k)]
        try:
            prompt = (
                f"{SECOND_PASS_PROMPT}\n\n"
                f"Current result (JSON): {json.dumps({k: res.get(k) for k in ['invoice_date','invoice_number','amount','due_date']})}\n\n"
                f"Original text between triple backticks:\n```\n{text}\n```\n"
            )
            # Ask model to fill only missing fields, keeping the same four keys
            second = call_ollama_json(prompt) or {}
            second = {k: second.get(k) for k in allowed}
            # Clean and normalize second pass values
            for k in ['invoice_date', 'invoice_number', 'amount', 'due_date']:
                v = second.get(k)
                if isinstance(v, str):
                    second[k] = v.strip()
                elif v is None:
                    second[k] = None
                else:
                    second[k] = str(v)
            for k in ['invoice_date', 'due_date']:
                v = second.get(k)
                if isinstance(v, str) and v:
                    iso = parse_datestr(v)
                    if iso:
                        second[k] = iso
            v = second.get('amount')
            if isinstance(v, str) and v:
                cleaned = re.sub(r"[^0-9.\-]", "", v)
                try:
                    if cleaned and cleaned not in ("-", ".", "-."):
                        num = float(cleaned)
                        cleaned = ("%.2f" % num).rstrip('0').rstrip('.')
                except Exception:
                    pass
                second['amount'] = cleaned or v
            # Merge: only replace fields that were missing in the first pass
            for k in missing_keys:
                if second.get(k):
                    res[k] = second[k]
        except Exception:
            pass

    # Targeted single-field fallback for any still-missing field
    if any(res.get(k) in (None, "") for k in ['invoice_date', 'invoice_number', 'amount', 'due_date']):
        domain = detect_domain(text)
        # Build minimal context lines with explicit signals
        signals = [
            'invoice date', 'billing date', 'bill date', 'statement date',
            'due date', 'pay by', 'autopay', 'payment due',
            'total amount', 'amount due', 'amount payable', 'this month', 'charges',
            'invoice no', 'invoice #', 'bill no', 'bill number', 'account number', 'airtel black id', 'account no'
        ]
        ctx_lines: list[str] = []
        for ln in text.splitlines():
            low = ln.lower()
            if any(sig in low for sig in signals):
                ctx_lines.append(ln.strip())
            if len(ctx_lines) >= 50:
                break
        minimal = "\n".join(ctx_lines[:50]) or text[:2000]
        for field in ['invoice_date', 'invoice_number', 'amount', 'due_date']:
            if not res.get(field):
                val = call_ollama_single(field, minimal, domain)
                if val:
                    if field in ('invoice_date', 'due_date'):
                        iso = parse_datestr(val) or val
                        res[field] = iso
                    elif field == 'amount':
                        cleaned = re.sub(r"[^0-9.\-]", "", val)
                        try:
                            if cleaned and cleaned not in ("-", ".", "-."):
                                num = float(cleaned)
                                cleaned = ("%.2f" % num).rstrip('0').rstrip('.')
                        except Exception:
                            pass
                        res[field] = cleaned or val
                    else:
                        res[field] = val
    return res, (model_used or 'legacy')
