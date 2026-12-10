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

    def test_matrix_os_with_paid_runner_on_push_fails(self):
        text = (
            'on:\n  push:\n    branches: [main]\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  build:\n    strategy:\n      matrix:\n        os: [ubuntu-latest, windows-latest]\n'
            '    runs-on: ${{ matrix.os }}\n    timeout-minutes: 5\n'
        )
        errors = workflow_errors('build.yml', text)
        self.assertTrue(any('windows-latest runner on push' in error for error in errors), errors)

    def test_matrix_os_block_list_and_include_fail(self):
        block = (
            'on:\n  pull_request:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  build:\n    strategy:\n      matrix:\n        os:\n          - ubuntu-latest\n'
            '          - macos-14\n    runs-on: ${{ matrix.os }}\n    timeout-minutes: 5\n'
        )
        include = (
            'on:\n  pull_request:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  build:\n    strategy:\n      matrix:\n        include:\n          - runner: ubuntu-latest\n'
            '          - runner: windows-2022\n    runs-on: ${{ matrix.runner }}\n    timeout-minutes: 5\n'
        )
        self.assertTrue(any('macos-14' in error for error in workflow_errors('a.yml', block)))
        self.assertTrue(any('windows-2022' in error for error in workflow_errors('b.yml', include)))

    def test_matrix_of_linux_runners_passes(self):
        text = (
            'on:\n  pull_request:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  build:\n    strategy:\n      matrix:\n        os: [ubuntu-latest, ubuntu-22.04]\n'
            '    runs-on: ${{ matrix.os }}\n    timeout-minutes: 5\n'
        )
        self.assertEqual(workflow_errors('build.yml', text), [])

    def test_flow_style_triggers_fail(self):
        for trigger in ('on: [push, pull_request]', "'on': [pull_request]", 'on: push'):
            with self.subTest(trigger=trigger):
                text = (
                    trigger + '\nconcurrency:\n  cancel-in-progress: true\n'
                    'jobs:\n  win:\n    runs-on: windows-latest\n    timeout-minutes: 5\n'
                )
                self.assertTrue(any('windows-latest runner on' in error for error in workflow_errors('x.yml', text)))
        self.assertEqual(trigger_keys('on: [push, pull_request]\n'), ['push', 'pull_request'])

    def test_versioned_paid_labels_fail(self):
        for label in ('macos-14', 'windows-2022', "'macos-13-xlarge'", '[windows-2019]'):
            with self.subTest(label=label):
                text = (
                    'on:\n  pull_request:\n'
                    'concurrency:\n  cancel-in-progress: true\n'
                    f'jobs:\n  job:\n    runs-on: {label}\n    timeout-minutes: 5\n'
                )
                self.assertTrue(any('runner on pull_request' in error for error in workflow_errors('x.yml', text)))

    def test_tag_push_release_build_passes(self):
        text = (
            'on:\n  push:\n    tags: ["v*"]\n  workflow_dispatch:\n'
            'concurrency:\n  cancel-in-progress: true\n'
            'jobs:\n  win:\n    runs-on: windows-latest\n    timeout-minutes: 30\n'
        )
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
