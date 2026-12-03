"""Original engine boundary; preserve old numerical methods and raw evidence."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from modern_datcom.native_backend import (NativeEngine, NativeRunRequest, NativeRunResult,
    NativeResultLifecycle, run_native, digest, table_series, quantity_unit, parse_native_output)
from modern_datcom.validation.parser import parse_output, Table


class NativeBackendTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.engine = NativeEngine.external(Path(sys.executable))

    def execute(self, script, *, data=b'CASEID USER INPUT\r\nNEXT CASE\r\n', timeout=3, cancel=None):
        actual_popen = subprocess.Popen
        def launch(command, **kwargs):
            self.assertEqual(command, [str(self.engine.executable)])
            return actual_popen([sys.executable, '-c', script], **kwargs)
        with patch('modern_datcom.native_backend._launch_process', side_effect=launch):
            return run_native(NativeRunRequest(data, self.engine, timeout), self.base, cancel=cancel)

    def success(self):
        source = ROOT / 'references/validation/windows/ex3.out'
        return self.execute('from pathlib import Path; import shutil; '
            f'shutil.copyfile({str(source)!r}, "datcom.out"); print("stdout evidence")')

    def test_raw_input_and_outputs_are_archived(self):
        result = self.success()
        self.assertTrue(result.successful)
        self.assertEqual((result.archive/'input.inp').read_bytes(), b'CASEID USER INPUT\r\nNEXT CASE\r\n')
        self.assertFalse(result.metadata['output_existed_before'])
        self.assertTrue(result.metadata['output_generated'])
        self.assertGreater(result.metadata['output_size_bytes'], 0)
        self.assertIsNotNone(result.metadata['output_mtime_ns'])
        self.assertIn('stdout evidence', (result.archive/'stdout.log').read_text())
        self.assertEqual(result.metadata['engine']['sha256'], self.engine.sha256)
        self.assertEqual(result.metadata['input_sha256'], digest((result.archive/'input.inp').read_bytes()))
        self.assertEqual(json.loads((result.archive/'run.json').read_text(encoding='utf-8'))['status'], 'COMPLETED')

    def test_independent_runs_never_reuse_datcom_out(self):
        first = self.success()
        second = self.execute('print("no output")')
        self.assertNotEqual(first.archive, second.archive)
        self.assertEqual(second.status, 'NO_OUTPUT')
        self.assertIsNone(second.output)

    def test_nonzero_exit_keeps_raw_but_no_current_result(self):
        result = self.execute('from pathlib import Path; import sys; Path("datcom.out").write_text("partial"); sys.exit(7)')
        self.assertEqual(result.status, 'CRASH')
        self.assertEqual(result.metadata['returncode'], 7)
        self.assertEqual((result.archive/'datcom.out').read_text(), 'partial')
        self.assertFalse(result.successful)

    def test_timeout_kills_process(self):
        result = self.execute('import time; time.sleep(10)', timeout=.2)
        self.assertEqual(result.status, 'TIMEOUT')
        self.assertTrue(result.metadata['timed_out'])
        self.assertIsNotNone(result.metadata['returncode'])

    def test_cancel_before_launch(self):
        event = threading.Event(); event.set()
        result = self.execute('raise RuntimeError("must not execute")', cancel=event)
        self.assertEqual(result.status, 'CANCELLED')
        self.assertNotIn('pid', result.metadata)

    def test_cancel_running_process(self):
        event = threading.Event()
        timer = threading.Timer(.2, event.set); timer.start()
        try: result = self.execute('import time; time.sleep(10)', cancel=event)
        finally: timer.cancel()
        self.assertEqual(result.status, 'CANCELLED')
        self.assertFalse(result.metadata['timed_out'])

    def test_incomplete_output_is_not_success(self):
        result = self.execute('from pathlib import Path; Path("datcom.out").write_text("incomplete")')
        self.assertEqual(result.status, 'OUTPUT_REJECTED')
        self.assertEqual(result.metadata['parser_status'], 'REJECTED')

    def test_original_input_errors_do_not_become_current(self):
        source=ROOT/'references/validation/windows/ex3.out'
        result=self.execute('from pathlib import Path; '
            f'data=Path({str(source)!r}).read_bytes(); '
            'Path("datcom.out").write_bytes(b" ** ERROR ** 0*A 0*B 0*C 0*D 1*E 0*F\\n"+data)')
        self.assertEqual(result.status,'COMPLETED_WITH_INPUT_ERRORS')
        self.assertFalse(result.successful)
        self.assertEqual(len(result.metadata['input_errors']),1)
        self.assertIsNotNone(result.output)

    def test_invalid_deck_never_launches(self):
        for data in (b'', b'\0bad', '迎角'.encode('utf-8')):
            with self.subTest(data=data), self.assertRaises((ValueError, UnicodeDecodeError)):
                run_native(NativeRunRequest(data, self.engine), self.base)
        self.assertFalse(list(self.base.iterdir()))

    def test_invalid_timeout(self):
        for timeout in (0, -1, float('nan'), float('inf'), 3601):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                NativeRunRequest(b'input', self.engine, timeout).validate()

    def test_modified_executable_is_rejected(self):
        path = self.base/'engine.exe'; path.write_bytes(b'first')
        engine = NativeEngine.external(path); path.write_bytes(b'second')
        with self.assertRaisesRegex(ValueError, 'hash changed'): engine.verify()

    def test_runtime_hash_is_checked(self):
        exe = self.base/'engine.exe'; exe.write_bytes(b'engine')
        (self.base/'runtime.dll').write_bytes(b'changed')
        engine = NativeEngine(exe, digest(b'engine'), 'test', runtime_files=(('runtime.dll', digest(b'old')),))
        with self.assertRaisesRegex(ValueError, 'runtime hash mismatch'): engine.verify()

    def test_result_transaction_rejects_stale_finish(self):
        lifecycle = NativeResultLifecycle(); token = lifecycle.begin()
        result = NativeRunResult('COMPLETED', 'test', self.base, {})
        lifecycle.invalidate()
        self.assertFalse(lifecycle.finish(token, result))
        self.assertIsNone(lifecycle.result)
        self.assertEqual(lifecycle.state, 'RESULT_STALE')

    def test_failed_transaction_does_not_restore_old_result(self):
        lifecycle = NativeResultLifecycle()
        success = NativeRunResult('COMPLETED', 'test', self.base, {})
        self.assertTrue(lifecycle.finish(lifecycle.begin(), success))
        token = lifecycle.begin()
        self.assertIsNone(lifecycle.result)
        self.assertFalse(lifecycle.finish(token, NativeRunResult('CRASH', 'test', self.base, {})))
        self.assertEqual(lifecycle.state, 'CALCULATION_FAILED')

    def test_ndm_and_blanks_are_plot_holes(self):
        table = Table('static', ['ALPHA', 'CL'], 1, {'derivative_units':'per_degree'}, [
            {'values':{'ALPHA':{'status':'value','value':0}, 'CL':{'status':'value','value':0}}},
            {'values':{'ALPHA':{'status':'value','value':2}, 'CL':{'status':'no_datcom_method','value':None}}}])
        self.assertEqual(table_series(table, 'CL'), ((0,0), None))
        self.assertEqual(quantity_unit(table, 'CLA'), '1/degree')
        self.assertEqual(quantity_unit(table, 'CL'), 'dimensionless')
        table.context['derivative_units']='per_radian'
        self.assertEqual(quantity_unit(table, 'CMA'), '1/rad')

    def test_all_distributed_expected_outputs_still_parse(self):
        for variant in ('windows','linux'):
            for n in range(1,12):
                with self.subTest(variant=variant, case=n):
                    parsed=parse_output(ROOT/f'references/validation/{variant}/ex{n}.out')
                    self.assertTrue(parsed.complete)
                    self.assertGreater(len(parsed.tables)+len(parsed.uninterpreted_numeric_records), 0)

    def test_caseid_cannot_replace_actual_component_heading(self):
        parsed=parse_native_output(ROOT/'references/validation/windows/ex3.out')
        self.assertEqual(parsed.tables[0].context['configuration'],'DATCOM BODY ALONE CONFIGURATION')
        self.assertEqual(parsed.tables[1].context['configuration'],'WING ALONE CONFIGURATION')
        self.assertIn('CONFIGURATION BUILDUP',parsed.tables[0].context['case_id'])


if __name__=='__main__': unittest.main()
