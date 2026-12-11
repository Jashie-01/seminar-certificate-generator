"""Participant data and its normalized identity."""


class Participant:
    def __init__(self, name, email, college=""):
        normalized_name = " ".join(str(name or "").split()).title()
        normalized_email = str(email or "").strip().lower()
        if not normalized_name:
            raise ValueError("Participant name is required.")
        if not normalized_email:
            raise ValueError("Participant email is required.")

        self.name = normalized_name
        self.email = normalized_email
        self._college = str(college or "").strip()
        self.__email_key = normalized_email.casefold()

    @property
    def college(self):
        return self._college

    @property
    def email_key(self):
        return self.__email_key

    def to_user_values(self):
        return self.name, self.email, self.college
