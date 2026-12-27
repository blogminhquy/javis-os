"""A report that says part of the DATA is not good enough is not a job that did not finish (issue #2715).

    python tests/run.py kanban_unfinished_words
"""
from _paths import ROOT, SERVER  # noqa: F401

import sys

import pytest

import tasks


@pytest.mark.parametrize("line", [
    "Đã lưu 12/12 quyết định, 9 tin chưa đạt TOP/HIGH",
    "9 tin chưa đạt TOP/HIGH, đã lưu đủ 12/12",
    "Chưa đạt TOP/HIGH: 9 tin. Đã ghi đủ vào Supabase.",
    "Đã đối soát 40/40 đơn, 3 khách chưa hoàn thành thanh toán",
    "Đã hoàn tất báo cáo: 2 trang không chạy được quảng cáo",
])
def test_a_finished_job_about_unfinished_data_passes(line):
    assert not tasks.says_unfinished(line)


@pytest.mark.parametrize("line", [
    "Chưa hoàn thành: mới lưu 7/12 quyết định",
    "Đã lưu 7/12, chưa xong",
    "KHÔNG ĐẠT vì sai chữ trên ảnh",
    "Kết luận: không đạt",
    "Bản này chưa đạt yêu cầu nghiệm thu",
    "Đã lưu 12/12 nhưng chưa hoàn thành bước gửi báo cáo",
    "Could not complete the export",
    "Đã hoàn thành phần đọc file, chưa hoàn thành phần gửi báo cáo",
    "Đã hoàn thành 3 bước đầu, bước 4 chưa xong",
    "Đã xong bước 1/1, chưa hoàn thành bước 2",
    "Kết quả nghiệm thu: chưa đạt",
    "Bài viết chưa đạt vì thiếu ảnh",
])
def test_a_job_that_did_not_finish_is_still_caught(line):
    assert tasks.says_unfinished(line)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
