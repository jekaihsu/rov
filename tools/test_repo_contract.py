"""The workflow and browser-launch rules hold on this tree."""
import unittest

from repo_contract import (
    bundler_errors,
    chromium_launch_errors,
    data_url_import_errors,
    trigger_keys,
    workflow_errors,
    workflow_report,
)


class RepoContractTests(unittest.TestCase):
    def test_current_workflows_pass(self):
        self.assertEqual(workflow_report(), [])

    def test_paid_runner_on_pull_request_fails(self):
        text = 'on:\n  pull_request:\njobs:\n  win:\n    runs-on: windows-latest\n    timeout-minutes: 5\n'
        text += 'concurrency:\n  cancel-in-progress: true\n'
        errors = workflow_errors('desktop.yml', text)
        self.assertTrue(any('windows-latest' in error for error in errors))

    def test_dispatch_only_windows_job_passes(self):
        text = (
            'on:\n  workflow_dispatch:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  win:\n    runs-on: windows-latest\n    timeout-minutes: 30\n'
        )
        self.assertEqual(workflow_errors('desktop.yml', text), [])

    def test_comment_mentioning_pull_request_is_not_a_trigger(self):
        text = (
            '# Never on pull_request or push\n'
            'on:\n  workflow_dispatch:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  win:\n    runs-on: windows-latest\n    timeout-minutes: 30\n'
        )
        self.assertEqual(trigger_keys(text), ['workflow_dispatch'])
        self.assertEqual(workflow_errors('desktop.yml', text), [])

    def test_missing_timeout_fails(self):
        text = 'on:\n  push:\nconcurrency:\n  cancel-in-progress: true\njobs:\n  job:\n    runs-on: ubuntu-latest\n'
        errors = workflow_errors('pages.yml', text)
        self.assertTrue(any('timeout-minutes' in error for error in errors))

    def test_browser_workflow_rejects_an_unfiltered_glob(self):
        text = (
            'on:\n  pull_request:\n    paths:\n      - "**"\n      - "simulator/viewer/**"\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  browser:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n'
        )
        errors = workflow_errors('browser.yml', text)
        self.assertTrue(any('**' in error for error in errors))

    def test_chromium_and_data_url_modules(self):
        self.assertEqual(chromium_launch_errors(), [])
        self.assertEqual(data_url_import_errors(), [])
        self.assertEqual(bundler_errors(), [])


if __name__ == '__main__':
    unittest.main()
