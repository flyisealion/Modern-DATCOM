"""Build the optional read-only HEADR observer from the pinned Original source."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_HASH = "03eb47b94bdcb3aa0865b34fd496c67d4b65bec4ee6e4635ae3cb2c3de8d1a88"
ANCHOR = "      CALL INTERM(1,NALP,ALSCHD,DATA,NDMF,NAF)"
# All quantities are read at the point handed to the Original static table printer.
HOOK = """      IF ((ICONF.EQ.8.OR.ICONF.EQ.10).AND..NOT.VFPL
     &    .AND..NOT.TVTPAN) THEN
        OPEN(NEWUNIT=INPU,FILE='fixed-stick.dat',STATUS='UNKNOWN',
     &       POSITION='APPEND',ACTION='WRITE')
        JMODE=0
        IF (SUBSON.AND..NOT.GROUND.AND..NOT.POWFLG
     &    .AND..NOT.TRIM.AND..NOT.TRIMC.AND..NOT.PRPOWR
     &    .AND..NOT.JETPOW.AND..NOT.CTAB) THEN
          IF (.NOT.SYMFP.AND..NOT.ASYFP) JMODE=1
          IF (ASYFP.AND..NOT.SYMFP.AND.F(18).EQ.4.) JMODE=3
          IF (SYMFP.AND.F(17).EQ.1..AND.HTPL.AND.WGPL
     &        .AND.F(74).LT.1.) JMODE=2
        END IF
        WRITE(INPU,'(A,6(1X,I4),7(1X,ES24.16E3))')
     &   'T',ICONF,IDIM,NALP,JMODE,M,L,
     &   FLC(M+2),XCG,ZCG,CBAR,A(122)*XL/SC,SRF,BLRF
        WRITE(INPU,'(74A1)') IDCASE
        DO JNPO=1,NALP
          WRITE(INPU,'(6(1X,ES24.16E3))') ALSCHD(JNPO),
     &         DATA(JNPO+40),DATA(JNPO+60),DATA(JNPO+20),
     &         DATA(JNPO),DATA(JNPO+80)
        END DO
        CLOSE(INPU)
      END IF
"""

CONTROL_DECL = "!     SYMMETRICAL FLAP DATA DEFINITION"
EXTRA_COMMON = """      COMMON /HTDATA/ OBSHA(195),OBSHB(49)
      COMMON /IDWASH/ OBSPDW,OBSDW(60)
"""
CONTROL_ANCHOR = "          WRITE(6,1470)\n          CALL SWRITE(8,FOR"
# Use the original array stride and emit only requested DELTA columns.
CONTROL_HOOK = """          IF (SUBSON.AND.WGPL.AND.HTPL.AND.BO.AND.VTPL
     &        .AND.FTYPE.EQ.1..AND..NOT.VFPL.AND..NOT.TVTPAN) THEN
            OPEN(NEWUNIT=IOBS,FILE='fixed-elevator.dat',
     &        STATUS='UNKNOWN',POSITION='APPEND',ACTION='WRITE')
            WRITE(IOBS,*) 'E ',M,K,IDIM,NALPHA,NDELTA
            WRITE(IOBS,'(74A1)') IDCASE
            WRITE(IOBS,*) DBLE(FLC(M+2)),DBLE(UNUSED),DBLE(OBSHB(43))
            WRITE(IOBS,*) DBLE(XCG),DBLE(ZCG),DBLE(CBAR),DBLE(SREF)
            DO JOBS=1,NALPHA
              WRITE(IOBS,*) DBLE(ALPHA(JOBS)),DBLE(OBSDW(20+JOBS))
            END DO
            DO IDEF=1,NDELTA
              WRITE(IOBS,*) DBLE(DELTA(IDEF)),DBLE(DCL(IDEF)),
     &          DBLE(DCM(IDEF)),DBLE(DCDMIN(IDEF))
              DO JOBS=1,NALPHA
                WRITE(IOBS,*) DBLE(DCDI(JOBS+NALPHA*(IDEF-1)))
              END DO
            END DO
            CLOSE(IOBS)
          END IF
"""


def hook_digest():
    return sha256((HOOK+EXTRA_COMMON+CONTROL_HOOK).encode("ascii")).hexdigest()


def build(compiler):
    source = (ROOT / "references/digital_datcom/datcom.f").read_bytes()
    if sha256(source).hexdigest() != SOURCE_HASH:
        raise ValueError("Unrecognized Original source")
    text = source.decode("ascii").replace("\r\n","\n")
    for anchor, hook in ((ANCHOR,HOOK),(CONTROL_DECL,EXTRA_COMMON),(CONTROL_ANCHOR,CONTROL_HOOK)):
        if text.count(anchor) != 1 or max(map(len, hook.splitlines())) > 72:
            raise ValueError("Output hook mismatch: " + anchor)
        text = text.replace(anchor,hook + anchor)
    runtime = ROOT / "data/native_backend/runtime"
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        instrumented = Path(folder) / "observer.f"
        instrumented.write_text(text, encoding="ascii")
        exe = Path(folder) / "fixed-stick.exe"
        subprocess.run([compiler, "-std=legacy", str(instrumented), "-o", str(exe)], check=True)
        binary = exe.read_bytes()
    info = dict(source_sha256=SOURCE_HASH, hook_sha256=hook_digest(),
                executable_sha256=sha256(binary).hexdigest(),
                baseline_executable_sha256=json.loads((runtime / "manifest.json").read_text())["executable_sha256"],
                compiler=subprocess.check_output([compiler,"--version"], text=True).splitlines()[0])
    (runtime / "fixed-stick.exe").write_bytes(binary)
    (runtime / "fixed-stick.json").write_text(json.dumps(info, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default="gfortran")
    build(parser.parse_args().compiler)
