"""สร้าง bcrypt hash ของรหัสผ่านแอดมิน เพื่อเอาไปใส่ ADMIN_PASSWORD_HASH ใน secrets"""
import getpass

import security

pw = getpass.getpass("ตั้งรหัสผ่านแอดมิน (อย่างน้อย 10 ตัวอักษร): ")
if getpass.getpass("พิมพ์ซ้ำอีกครั้ง: ") != pw:
    raise SystemExit("รหัสผ่านสองครั้งไม่ตรงกัน")
if len(pw) < 10:
    raise SystemExit("รหัสผ่านแอดมินควรยาวอย่างน้อย 10 ตัวอักษร")
try:
    print("\nADMIN_PASSWORD_HASH =", f'"{security.hash_password(security.clean_password(pw))}"')
except security.ValidationError as e:
    raise SystemExit(str(e))
