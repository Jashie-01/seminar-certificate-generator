"""Certificate data and unique code generation."""

import hmac
import secrets
from datetime import date


class Certificate:
    MAX_CODE_ATTEMPTS = 10

    def __init__(self, participant, seminar_id, code):
        self.participant = participant
        self._seminar_id = int(seminar_id)
        self.__code = str(code).strip().upper()

    @classmethod
    def issue(cls, participant, seminar_id, used_codes=None):
        seen_codes = used_codes if used_codes is not None else set()
        generated_codes = set(seen_codes)
        attempts = 0
        while attempts < cls.MAX_CODE_ATTEMPTS:
            attempts += 1
            code = f"CERT-{date.today().year}-{secrets.token_hex(3).upper()}"
            if code in generated_codes:
                continue
            seen_codes.add(code)
            generated_codes.add(code)
            break
        else:
            raise ValueError("Could not generate a unique certificate code.")
        return cls(participant, seminar_id, code)

    @property
    def code(self):
        return self.__code

    @property
    def seminar_id(self):
        return self._seminar_id

    def matches_code(self, candidate):
        return hmac.compare_digest(
            self.__code,
            str(candidate or "").strip().upper(),
        )

    def to_record(self):
        return {
            "code": self.code,
            "participant": self.participant,
            "seminar_id": self.seminar_id,
        }
