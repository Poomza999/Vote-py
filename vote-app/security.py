"""ฟังก์ชันด้านความปลอดภัย: hash รหัสผ่าน, ตรวจ input, escape ข้อความก่อนแสดงผล"""
import re

import bcrypt

MIN_PW_LEN = 6
MAX_PW_BYTES = 72  # bcrypt ใช้ได้สูงสุด 72 ไบต์


class ValidationError(ValueError):
    """ข้อมูลที่รับเข้ามาไม่ถูกต้อง (ข้อความเป็นภาษาไทย แสดงให้ผู้ใช้เห็นได้)"""


def _clean(s):
    # ตัดอักขระที่มองไม่เห็น (เช่น zero-width) และรวมช่องว่างซ้ำ
    s = "".join(ch for ch in (s or "") if ch.isprintable() or ch.isspace())
    return " ".join(s.split())


def clean_name(s):
    s = _clean(s)
    if not 1 <= len(s) <= 50:
        raise ValidationError("ชื่อต้องยาว 1-50 ตัวอักษร")
    return s


def clean_title(s):
    s = _clean(s)
    if not 1 <= len(s) <= 200:
        raise ValidationError("หัวข้อต้องยาว 1-200 ตัวอักษร")
    return s


def clean_options(text):
    """รับข้อความหลายบรรทัด (บรรทัดละ 1 ตัวเลือก) คืนลิสต์ตัวเลือกที่สะอาดแล้ว"""
    options, seen = [], set()
    for line in (text or "").splitlines():
        opt = _clean(line)
        if not opt:
            continue
        if len(opt) > 100:
            raise ValidationError("แต่ละตัวเลือกต้องยาวไม่เกิน 100 ตัวอักษร")
        key = opt.casefold()
        if key in seen:
            raise ValidationError("มีตัวเลือกซ้ำกัน")
        seen.add(key)
        options.append(opt)
    if not 2 <= len(options) <= 10:
        raise ValidationError("ต้องมี 2-10 ตัวเลือก (บรรทัดละ 1 ตัวเลือก)")
    return options


def clean_password(pw):
    pw = pw or ""
    if len(pw) < MIN_PW_LEN:
        raise ValidationError(f"รหัสผ่านต้องยาวอย่างน้อย {MIN_PW_LEN} ตัวอักษร")
    if len(pw.encode("utf-8")) > MAX_PW_BYTES:
        raise ValidationError(f"รหัสผ่านยาวเกิน {MAX_PW_BYTES} ไบต์")
    return pw


def hash_password(pw):
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw, hashed):
    try:
        raw = (pw or "").encode("utf-8")
        if len(raw) > MAX_PW_BYTES:
            return False
        return bcrypt.checkpw(raw, hashed.encode("utf-8"))
    except (ValueError, TypeError, AttributeError):
        return False


def esc(text):
    """escape เครื่องหมายพิเศษของ Markdown เพื่อไม่ให้ข้อความผู้ใช้กลายเป็นลิงก์/รูป/สูตร"""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text))
