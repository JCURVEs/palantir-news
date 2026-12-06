"""Wait for this run's exact Pages upload, never an earlier run's artifact."""

import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def list_artifacts():
    repository = os.environ['GITHUB_REPOSITORY']
    run_id = os.environ['GITHUB_RUN_ID']
    request = Request(
        f'https://api.github.com/repos/{repository}/actions/runs/{run_id}/artifacts?per_page=100',
        headers={'Authorization': f"Bearer {os.environ['GH_TOKEN']}",
                 'Accept': 'application/vnd.github+json', 'User-Agent': 'palantir-news-pages'},
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)['artifacts']


def wait_for_artifact(artifact_id, fetch=list_artifacts, sleep=time.sleep, attempts=6):
    if not str(artifact_id).isdigit():
        raise ValueError('Missing or invalid uploaded artifact ID')
    for attempt in range(attempts):
        try:
            artifacts = fetch()
            if any(str(item['id']) == str(artifact_id)
                   and item.get('name') == 'github-pages'
                   and not item.get('expired', False)
                   and item.get('size_in_bytes', 0) > 0 for item in artifacts):
                print('Uploaded Pages artifact is visible in this workflow run.')
                return
        except HTTPError as error:
            if error.code not in (404, 429, 500, 502, 503, 504):
                raise
            print(f'Artifact metadata temporarily unavailable (HTTP {error.code}).')
        except URLError:
            print('Artifact metadata temporarily unreachable.')
        if attempt + 1 < attempts:
            print(f'Waiting for Pages artifact metadata ({attempt + 1}/{attempts})...')
            sleep(10)
    raise RuntimeError('Uploaded Pages artifact did not become visible; refusing to deploy another artifact.')


if __name__ == '__main__':
    wait_for_artifact(os.environ.get('PAGES_ARTIFACT_ID', ''))
