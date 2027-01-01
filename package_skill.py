import json
import shutil
import zipfile
from pathlib import Path
from pingserver_v2.fixtures import NAMES, fixture
from pingserver_v2.report import export

root = Path(__file__).parent
skill = root / "skill" / "site-connectivity-diagnostician"

def package(file):
    with zipfile.ZipFile(file,"w",zipfile.ZIP_DEFLATED) as z:
        for path in sorted(skill.rglob("*")):
            if path.is_file() and path.suffix in ("",".md",".json",".py"):
                z.write(path,path.relative_to(skill.parent))
    with zipfile.ZipFile(file) as z:
        assert z.testzip() is None
        print(z.namelist())
if __name__ == "__main__":
    for name in ("LICENSE","NOTICE"):
        shutil.copyfile(root/name,skill/name)
    records = {}
    for name in NAMES:
        report = fixture(name)
        report["request_id"] = "demo-" + name
        records[name] = {fmt:export(report,fmt) for fmt in ("json","md")}
    (skill/"references"/"demos.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf8")
    package(skill.with_name(skill.name+"-v2.0.0-raccoon.zip"))
