"""
Klien protokol muse.ai untuk pendaftaran dan penukaran undangan (HTTP murni, tanpa browser)

Hanya untuk riset protokol dan pembelajaran pribadi. Pastikan Anda mematuhi ketentuan layanan situs target.
"""

import json
import random
import re
import time
import uuid

from curl_cffi import requests as cr

BASE = "https://muse.ai"

# Nomor versi TOS yang dikirim halaman onboarding; dapat berubah saat situs diperbarui
TOS_VERSION = "ntm_create_account:default_v1_meta_account_v3+docs_v2"

HEADERS_JSON = {
    "accept": "*/*",
    "content-type": "application/json",
    "origin": BASE,
    "referer": BASE + "/",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
}
HEADERS_GET = {
    "accept": "*/*",
    "referer": BASE + "/",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
}
HEADERS_HTML = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "navigate",
    "sec-fetch-dest": "document",
}

# Teks pengungkapan untuk accept-tos tetap berbahasa Jepang karena merupakan data protokol.
DISCLOSURE_TEXT_JA = (
    "次に進むことで、Muse利用規約およびMetaのAI利用規約に同意するものとします。"
    "これには利用者の権利と責任に関する重要な情報が含まれています。"
    "プライバシーに関するMuseのアプローチについて詳しくはMuseプライバシーポリシーをご覧ください。"
)


class MuseError(RuntimeError):
    """Kegagalan yang dapat diperkirakan dalam alur protokol"""


class MuseClient:
    """Satu akun = satu sesi (satu IP keluar)"""

    def __init__(self, proxy=None, impersonate="chrome131", lang="id-ID", timeout=30):
        self.fp = impersonate
        self.lang = lang
        self.proxy = proxy
        self.timeout = timeout
        self.s = cr.Session(impersonate=impersonate,
                            proxies={"http": proxy, "https": proxy} if proxy else None,
                            timeout=timeout)
        self.csrf = None

    # ---------- Utilitas ----------

    def _h(self, base, extra=None):
        h = dict(base)
        h["accept-language"] = self.lang
        if extra:
            h.update(extra)
        return h

    def _json(self, resp):
        try:
            return resp.json() or {}
        except Exception:
            return {}

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass

    # ---------- Alur pendaftaran ----------

    def open_home(self):
        return self.s.get(BASE + "/", impersonate=self.fp,
                          headers=self._h(HEADERS_HTML))

    def restart(self, resume=False):
        """Mulai alur pendaftaran dan kembalikan csrf_token"""
        r = self.s.post(BASE + "/api/auth/native/restart", impersonate=self.fp,
                        headers=self._h(HEADERS_JSON), data=json.dumps({"resume": resume}))
        if r.status_code != 201:
            raise MuseError(f"restart {r.status_code}: {r.text[:120]}")
        self.csrf = self._json(r).get("csrf_token")
        if not self.csrf:
            raise MuseError("restart tidak mengembalikan csrf_token")
        return self.csrf

    def _auth_headers(self):
        h = self._h(HEADERS_JSON)
        if self.csrf:
            h["X-Hatch-CSRF-Token"] = self.csrf
            h["X-Hatch-Waterfall-Id"] = _uuid()
            h["X-Hatch-Caa-Reg-Entry-Point"] = "login_home"
        return h

    def send_otp(self, email):
        r = self.s.post(BASE + "/api/auth/native/send-otp", impersonate=self.fp,
                        headers=self._auth_headers(), data=json.dumps({"contact_point": email}))
        if r.status_code not in (200, 201):
            raise MuseError(f"send-otp {r.status_code}: {r.text[:120]}")
        return self._json(r)

    def confirm_otp(self, code):
        """Wajib: supports_muse_link_transparency harus bernilai true"""
        r = self.s.post(BASE + "/api/auth/native/confirm-otp", impersonate=self.fp,
                        headers=self._auth_headers(),
                        data=json.dumps({"otp_code": code,
                                         "remember_device": True,
                                         "supports_muse_link_transparency": True}))
        if r.status_code != 200:
            raise MuseError(f"confirm-otp {r.status_code}: {r.text[:120]}")
        return self._json(r)

    def register_completion(self, date_of_birth, first_name, last_name, remember_device=True):
        """
        Selesaikan pendaftaran. Perhatikan arti field:
          first_name = nama depan (given name)
          last_name  = nama belakang (family name)
        Tanggal lahir yang kurang dari sekitar 18 tahun akan ditolak server (403).
        """
        body = {
            "date_of_birth": date_of_birth,
            "first_name": first_name,
            "last_name": last_name,
            "tos_content_version": TOS_VERSION,
            "remember_device": remember_device,
        }
        r = self.s.post(BASE + "/api/auth/native/register-completion", impersonate=self.fp,
                        headers=self._auth_headers(), data=json.dumps(body))
        if r.status_code != 200:
            raise MuseError(f"register-completion {r.status_code}: {r.text[:120]}")
        data = self._json(r)
        self.account_id = (data.get("auth_meta_session") or {}).get("frl_account_id")
        return data

    def session_cookie(self, name="hatch_sess"):
        for c in self.s.cookies.jar:
            if c.name == name:
                return c.value
        return None

    # ---------- Aktivasi ----------

    def accept_tos(self):
        """Wajib dipanggil; jika tidak, endpoint hatch berikutnya menghasilkan 403"""
        body = {
            "saw_meta_ai_tos": False,
            "client_request_timestamp": str(int(time.time())),
            "entry_point": "web_onboarding_flow",
            "nux_type": "ROW",
            "disclosure_version": "HATCH_ROW_v0",
            "disclosure_text": DISCLOSURE_TEXT_JA,
        }
        return self.s.post(BASE + "/api/hatch/accept-tos", impersonate=self.fp,
                           headers=self._h(HEADERS_JSON), data=json.dumps(body))

    def invite(self):
        return self.s.get(BASE + "/api/hatch/invite", impersonate=self.fp,
                          headers=self._h(HEADERS_GET))

    def is_live(self):
        """invite 200 = akun valid; 401/403 = tidak memiliki akses hatch"""
        try:
            return self.invite().status_code == 200
        except Exception:
            return False

    def wake_vm(self):
        """Wajib dipanggil; jika tidak, penukaran dapat salah menghasilkan invalid"""
        r = self.s.get(BASE + "/?aymh_complete=1", impersonate=self.fp,
                       headers=self._h(HEADERS_HTML))
        m = re.search(r'vmId[\\"]*:[\\"]*([0-9a-fA-F-]{36})', r.text)
        if not m:
            return None
        vm_id = m.group(1)
        self.s.post(BASE + "/api/hatch/vm/wake", impersonate=self.fp,
                    headers=self._h(HEADERS_JSON),
                    data=json.dumps({"vm_id": vm_id,
                                     "retry_count": 0,
                                     "connect_attempt_id": _uuid(),
                                     "wake_trigger": "resume"}))
        return vm_id

    def stateful_sharing(self):
        return self.s.post(BASE + "/api/hatch/stateful-sharing", impersonate=self.fp,
                           headers=self._h(HEADERS_JSON), data="")

    # ---------- Penukaran ----------

    def redeem(self, code):
        """
        Tukarkan kode undangan. Mengembalikan (ok, reason).
          reason: redeemed | already_redeemed | used_up | invalid
        """
        r = self.s.post(BASE + "/api/hatch/invite-code/redeem", impersonate=self.fp,
                        headers=self._h(HEADERS_JSON),
                        data=json.dumps({"code": code, "supportsRedemptionStatus": True}))
        if r.status_code == 200 and '"success":true' in r.text:
            return True, "redeemed"
        data = self._json(r)
        return False, data.get("reason") or f"http-{r.status_code}"

    def scratch_code(self):
        """Ambil kode undangan milik sendiri setelah penukaran berhasil"""
        r = self.s.post(BASE + "/api/hatch/invite", impersonate=self.fp,
                        headers=self._h(HEADERS_JSON), data="")
        if r.status_code != 200:
            return None
        return self._json(r).get("code")


def _uuid():
    return str(uuid.uuid4())


def random_dob(min_year=1970, max_year=1999):
    return (f"{random.randint(min_year, max_year)}-"
            f"{random.randint(1, 12):02d}-"
            f"{random.randint(1, 28):02d}")
