from job_radar.resume_optimization.selection import is_resume_file


def test_title_can_mark_a_resume_when_original_file_name_does_not() -> None:
    assert is_resume_file("后端开发简历", {"file_name": "2300360230.pdf"})


def test_interview_question_is_not_a_resume_file() -> None:
    assert not is_resume_file("Python 后端常考面试题", {"file_name": "python-interview.md"})
