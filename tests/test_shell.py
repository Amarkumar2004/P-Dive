import pytest
import numpy as np
from engines.screen import Frame, Rect
from engines.vision import Element, Analysis, shell


def row(kind="tray",name="",id=""):
    return dict(type=kind,name=name,id=id,enabled=True,box=[30,20,40,30])


@pytest.mark.parametrize("name,label", [
    ("Show hidden icons","Hidden icons"), ("Volume: 40%","Volume"),
    ("Battery status: 88%","Battery"), ("Network Internet access","Network"),
    ("Ethernet connected","Network / Ethernet"),("Wi-Fi connected","Network / Wi-Fi")])
def test_native_role(name,label):
    item=shell.classify(row(name=name))
    assert item.text==label and not item.tentative and item.confidence is None


def test_no_position_guess_or_ambiguous_assumption():
    assert shell.classify(row()).tentative
    assert shell.classify(row(name="Volume Battery")).tentative
    assert shell.classify(row(name="Network"),"Ethernet").tentative
    assert shell.classify(row(name="Network"),"Ethernet").text=="Network / Ethernet?"
    assert shell.classify(row(name="Network"),"").text=="Network"
    assert shell.classify(row("app","")).tentative


def test_disabled_back_and_unknown_navigation():
    item=shell.classify(dict(row("nav",id="backButton"),enabled=False))
    assert item.text=="Back" and "disabled" in item.display and item.center==(50,35)
    assert shell.classify(row("nav",id="newButton")).tentative


def test_mask_and_display_boundary():
    p=dict(rows=[row("app","Demo")])
    assert not shell.decode(p,Rect(0,0,45,35))
    assert not shell.decode(p,Rect(0,0,200,100),Rect(55,22,20,20))
    assert shell.decode(p,Rect(0,0,200,100))[0].text=="Demo"


def test_file_labels_replace_only_overlapping_ocr():
    item=shell.classify(row("item","test.txt"))
    wrong=Element("Text",Rect(32,22,30,20),"tesl.txt",.92)
    other=Element("Text",Rect(75,60,15,10),"another",.7)
    result=shell.merge(Analysis(None,(wrong,other),45),[item])
    assert result.elements==(item,other) and other.tentative
    assert wrong in shell.merge(Analysis(None,(wrong,),45),[shell.classify(row())]).elements


def test_changed_control_not_reused():
    bounds=Rect(0,0,100,100)
    before=Frame(bounds,np.zeros((100,100,3),np.uint8),0)
    image=before.pixels.copy()
    image[25,38]=255
    after=Frame(bounds,image,1)
    app=shell.classify(row("app","Demo"))
    assert shell.stable(app,before,before) and not shell.stable(app,before,after)
