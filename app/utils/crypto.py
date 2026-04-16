"""
MPSEP Crypto — DPAPI 연동 Fernet 대칭키 암호화/복호화

Windows DPAPI(Data Protection API)를 사용하여 Fernet 키를 보호합니다.
config.json만 복사해도 다른 PC에서는 복호화할 수 없습니다.

키 저장 위치: %LOCALAPPDATA%/MPSEP/key.dat (DPAPI로 암호화된 Fernet 키)
"""

import os
import sys
import base64
from cryptography.fernet import Fernet

from app.utils.logger import get_logger
from app.utils.paths import get_key_dir

logger = get_logger("MPSEP.crypto")

KEY_DIR = get_key_dir()
KEY_FILE = os.path.join(KEY_DIR, "key.dat")


def _dpapi_encrypt(data: bytes) -> bytes:
    """Windows DPAPI로 데이터를 암호화 (현재 사용자 범위)"""
    try:
        import win32crypt
        encrypted = win32crypt.CryptProtectData(
            data,
            "MPSEP_KEY",  # 설명 문자열
            None,         # 추가 엔트로피
            None,         # 예약
            None,         # 프롬프트 구조체
            0x01,         # CRYPTPROTECT_UI_FORBIDDEN
        )
        return encrypted
    except ImportError:
        # Windows가 아닌 환경 — 폴백 (개발용)
        logger.warning("DPAPI 미사용 — win32crypt를 찾을 수 없습니다 (비-Windows 환경)")
        return base64.b64encode(b"NOPROTECT:" + data)


def _dpapi_decrypt(encrypted: bytes) -> bytes:
    """Windows DPAPI로 데이터를 복호화"""
    try:
        import win32crypt
        _desc, decrypted = win32crypt.CryptUnprotectData(
            encrypted,
            None,  # 추가 엔트로피
            None,  # 예약
            None,  # 프롬프트 구조체
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        )
        return decrypted
    except ImportError:
        # 폴백 — NOPROTECT 접두어 확인
        decoded = base64.b64decode(encrypted)
        if decoded.startswith(b"NOPROTECT:"):
            return decoded[len(b"NOPROTECT:"):]
        raise ValueError("DPAPI 복호화 불가: win32crypt 모듈 없음")


def _get_or_create_fernet_key() -> bytes:
    """
    Fernet 키를 로드하거나 새로 생성합니다.
    키는 DPAPI로 암호화되어 key.dat에 저장됩니다.
    """
    os.makedirs(KEY_DIR, exist_ok=True)

    if os.path.exists(KEY_FILE):
        # 기존 키 로드
        with open(KEY_FILE, "rb") as f:
            encrypted_key = f.read()
        try:
            fernet_key = _dpapi_decrypt(encrypted_key)
            logger.debug("기존 Fernet 키 로드 성공")
            return fernet_key
        except Exception as e:
            logger.error(f"기존 키 복호화 실패 — 새 키 생성: {e}")

    # 새 키 생성
    fernet_key = Fernet.generate_key()
    encrypted_key = _dpapi_encrypt(fernet_key)

    with open(KEY_FILE, "wb") as f:
        f.write(encrypted_key)

    # Windows에서 파일 접근 제한 (현재 사용자만)
    if sys.platform == "win32":
        try:
            import subprocess
            subprocess.run(
                ["icacls", KEY_FILE, "/inheritance:r",
                 "/grant:r", f"{os.environ['USERNAME']}:F"],
                capture_output=True, check=True
            )
        except Exception as e:
            logger.warning(f"키 파일 ACL 설정 실패: {e}")

    logger.info("새 Fernet 키 생성 및 DPAPI 보호 저장 완료")
    return fernet_key


def _get_fernet() -> Fernet:
    """Fernet 인스턴스를 반환"""
    key = _get_or_create_fernet_key()
    return Fernet(key)


def encrypt_password(plain_password: str) -> str:
    """
    비밀번호를 Fernet으로 암호화하여 Base64 문자열로 반환합니다.

    Args:
        plain_password: 평문 비밀번호

    Returns:
        암호화된 문자열 (config.json에 저장용)
    """
    f = _get_fernet()
    encrypted = f.encrypt(plain_password.encode("utf-8"))
    result = encrypted.decode("utf-8")
    logger.debug("비밀번호 암호화 완료")
    return result


def decrypt_password(encrypted_password: str) -> str:
    """
    암호화된 비밀번호 문자열을 복호화합니다.

    Args:
        encrypted_password: encrypt_password()로 암호화된 문자열

    Returns:
        평문 비밀번호

    Raises:
        cryptography.fernet.InvalidToken: 복호화 실패 시
    """
    f = _get_fernet()
    decrypted = f.decrypt(encrypted_password.encode("utf-8"))
    result = decrypted.decode("utf-8")
    logger.debug("비밀번호 복호화 완료")
    return result


if __name__ == "__main__":
    print("=== MPSEP Crypto 테스트 ===")
    test_pw = "MySecretP@ssw0rd!"
    print(f"원본: {test_pw}")

    enc = encrypt_password(test_pw)
    print(f"암호화: {enc[:50]}...")

    dec = decrypt_password(enc)
    print(f"복호화: {dec}")

    assert dec == test_pw, "암호화/복호화 불일치!"
    print("\n✅ 암호화/복호화 테스트 통과")
    print(f"키 파일 위치: {KEY_FILE}")
