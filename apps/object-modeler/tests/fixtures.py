"""Generate a small, fictional authoring workspace for tests."""
from pathlib import Path
import shutil

from modeler.model import LIBRARY_NS, Workspace

LIBRARY = "OTM/example/ExampleLibrary_1_0_0.otm"
NAMESPACE = "https://example.org/model/example/v1"
ENTITY = "SampleObject"


def fixture(root, schemas):
    source = root / "source"
    work = root / "work"
    source.mkdir()
    workspace = Workspace(source, work, schemas)
    workspace.create(LIBRARY, NAMESPACE, "example-0100", ENTITY)
    sample_xml = f"""<otm:CoreObject xmlns:otm="{LIBRARY_NS}" name="{ENTITY}">
      <otm:Aliases/>
      <otm:Simple type="ota2:Empty"/>
      <otm:Summary><otm:Element name="Identifier" type="xsd:string" mandatory="true"/></otm:Summary>
      <otm:Detail/>
    </otm:CoreObject>"""
    workspace.replace_member(LIBRARY, ENTITY, sample_xml, workspace.digest(LIBRARY))
    linking_xml = f"""<otm:CoreObject xmlns:otm="{LIBRARY_NS}" name="LinkingObject">
      <otm:Aliases/>
      <otm:Simple type="ota2:Empty"/>
      <otm:Summary><otm:Element name="Sample" type="example-0100:SampleObject"/></otm:Summary>
      <otm:Detail/>
    </otm:CoreObject>"""
    workspace.replace_member(LIBRARY, None, linking_xml, workspace.digest(LIBRARY))
    baseline = Path(source, LIBRARY)
    baseline.parent.mkdir(parents=True)
    shutil.move(work / LIBRARY, baseline)
    return Workspace(source, work, schemas)
