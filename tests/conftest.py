"""テストは必ず一時フォルダで動かす（DEVLOG #80）。

以前は test_api.py の中で HAMORU_HOME を決めていたが、ほかのテストが先に hamoru.config を読み込むと
本物の data/ を使ってしまい、手元で pytest を動かすと曲が増えていた。conftest.py はどのテストよりも先に読まれる。
"""
import os
import tempfile

os.environ["HAMORU_HOME"] = tempfile.mkdtemp(prefix="hamoru_test_")
