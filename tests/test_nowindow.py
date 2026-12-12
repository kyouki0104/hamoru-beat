"""v1.4：Windows で cmd の窓を出さない（DEVLOG #69）。"""
def test_nowindow_flag():
    from hamoru import _nowindow as nw
    assert nw.add_flag(0) == nw.CREATE_NO_WINDOW
    assert nw.add_flag(nw.CREATE_NEW_CONSOLE) == nw.CREATE_NEW_CONSOLE
    nw.install()  # Windows 以外では何もしない
