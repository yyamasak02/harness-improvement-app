"""main にコミットされた版のスクリプトを、Claude Code のフックとして実行する。

  python3 -I -c "$(git show main:scripts/hooks/run_from_main.py)" <scripts/ の下のファイル名> [引数...]

作業中のブランチの版は実行しない。main の scripts/ を一時ディレクトリに取り出して実行し、終わったら消す。
main に対象のスクリプトが無ければ、何もせずに終わる。標準入力（フックの入力）と終了コードは、そのまま受け渡す。
起動に失敗したときの終了コードは 1 で、ツールの実行は止めない。止める必要がある検査のフックには使わない。
"""
import io
import os
import subprocess
import sys
import tarfile
import tempfile


def main(argv):
    """main の版のスクリプトを実行し、その終了コードを返す。

    Args:
        argv: スクリプトのファイル名と、スクリプトに渡す引数。

    Returns:
        スクリプトの終了コード。main にスクリプトが無ければ 0。
    """
    root = os.environ.get("CLAUDE_PROJECT_DIR") or "."
    archive = subprocess.run(["git", "-C", root, "archive", "main", "scripts"], capture_output=True)
    if archive.returncode != 0:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(tmp)
        script = os.path.join(tmp, "scripts", os.path.basename(argv[0]))
        if not os.path.isfile(script):
            return 0
        return subprocess.run([sys.executable, "-I", script, *argv[1:]]).returncode


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        sys.stderr.write("フックの起動に失敗しました: %s\n" % type(e).__name__)
        sys.exit(1)
