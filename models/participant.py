"""Participant data and its normalized identity."""


class Participant:
    def __init__(self, name, email, college="", student_member_id=""):
        normalized_name = " ".join(str(name or "").split()).title()
        normalized_email = str(email or "").strip().lower()
        normalized_student_member_id = str(student_member_id or "").strip()
        if not normalized_name:
            raise ValueError("Participant name is required.")
        if not normalized_email:
            raise ValueError("Participant email is required.")
        if len(normalized_student_member_id) > 100:
            raise ValueError("Student/member ID must be 100 characters or fewer.")

        self.name = normalized_name
        self.email = normalized_email
        self._college = str(college or "").strip()
        self._student_member_id = normalized_student_member_id
        self.__email_key = normalized_email.casefold()

    @property
    def college(self):
        return self._college

    @property
    def student_member_id(self):
        return self._student_member_id

    @property
    def email_key(self):
        return self.__email_key

    def to_user_values(self):
        return self.name, self.email, self.college, self.student_member_id
