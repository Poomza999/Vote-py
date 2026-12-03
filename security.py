"""ฟังก์ชันด้านความปลอดภัย: hash รหัสผ่าน, ตรวจ input, escape ข้อความก่อนแสดงผล"""
import re
import hashlib

import bcrypt

MIN_PW_LEN = 1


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
    # ไม่ตัดช่องว่างหรือแก้ไขรหัสผ่าน เพราะรหัสผ่านต้องตรงกับที่ผู้ใช้ตั้งทุกตัว
    if pw is None or len(pw) < MIN_PW_LEN:
        raise ValidationError("กรุณาตั้งรหัสผ่านอย่างน้อย 1 ตัวอักษร")
    return pw


def hash_password(pw):
    # SHA-256 ก่อน bcrypt เพื่อรองรับรหัสผ่านยาวเกินข้อจำกัด 72 ไบต์ของ bcrypt
    digest = hashlib.sha256(pw.encode("utf-8")).digest()
    return "sha256$" + bcrypt.hashpw(digest, bcrypt.gensalt()).decode("utf-8")


def verify_password(pw, hashed):
    try:
        raw = (pw or "").encode("utf-8")
        if hashed.startswith("sha256$"):
            digest = hashlib.sha256(raw).digest()
            return bcrypt.checkpw(digest, hashed.split("$", 1)[1].encode("utf-8"))
        # รองรับ hash แบบเดิมที่สร้างก่อนอัปเดต เพื่อไม่ให้ user เดิมล็อกอินไม่ได้
        if len(raw) > 72:
            return False
        return bcrypt.checkpw(raw, hashed.encode("utf-8"))
    except (ValueError, TypeError, AttributeError):
        return False


def esc(text):
    """escape เครื่องหมายพิเศษของ Markdown เพื่อไม่ให้ข้อความผู้ใช้กลายเป็นลิงก์/รูป/สูตร"""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text))
