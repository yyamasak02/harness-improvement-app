package runner

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"unicode/utf16"
)

// ErrWSLPath は WSL のパスに変換できないパスであることを示す。
var ErrWSLPath = errors.New("WSL のパスに変換できません")

// ToWSLPath は Windows のドライブ付き絶対パス（C:\a\b）を /mnt/c/a/b に変換する。UNC・相対パス・ドライブ無しは拒否する。
func ToWSLPath(p string) (string, error) {
	if strings.HasPrefix(p, `\\`) || strings.HasPrefix(p, "//") {
		return "", fmt.Errorf("%w: UNC パスは使えません", ErrWSLPath)
	}
	if len(p) < 3 || p[1] != ':' || !isASCIILetter(p[0]) || (p[2] != '\\' && p[2] != '/') {
		return "", fmt.Errorf("%w: ドライブ文字付きの絶対パスではありません", ErrWSLPath)
	}
	rest := strings.TrimRight(strings.ReplaceAll(p[3:], `\`, "/"), "/")
	for _, seg := range strings.Split(rest, "/") {
		if seg == ".." {
			return "", fmt.Errorf("%w: .. を含みます", ErrWSLPath)
		}
	}
	drive := strings.ToLower(p[:1])
	if rest == "" {
		return "/mnt/" + drive, nil
	}
	return "/mnt/" + drive + "/" + rest, nil
}

func isASCIILetter(b byte) bool { return (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') }

// WSLCommand は wsl.exe 経由で claude を実行する引数を組み立てる（wslDir は WSL 側のジョブディレクトリ）。
// --exec で WSL の既定シェルを通さず、各引数を argv のまま渡す。
func WSLCommand(distro, wslDir string, claudeArgs []string) []string {
	args := []string{"-d", distro, "--cd", wslDir, "--exec", "claude"}
	return append(args, claudeArgs...)
}

// WSLStatus は WSL 実行の可否と、選べる WSL 2 ディストロ。
type WSLStatus struct {
	Windows   bool     `json:"windows"`
	Supported bool     `json:"supported"`
	Distros   []string `json:"distros"`
	Reason    string   `json:"reason"`
}

// DetectWSL は `wsl.exe -l -v` の結果から WSL 2 のディストロを列挙する。exec は外部コマンド実行の注入点。
func DetectWSL(goos string, exec func(name string, args ...string) ([]byte, error)) WSLStatus {
	if goos != "windows" {
		return WSLStatus{Distros: []string{}, Reason: "Windows 版でのみ使えます"}
	}
	out, err := exec("wsl.exe", "-l", "-v")
	if err != nil {
		return WSLStatus{Windows: true, Distros: []string{}, Reason: "wsl.exe が見つからないか、WSL が有効ではありません"}
	}
	distros, total := parseWSLList(decodeWSLOutput(out))
	if total == 0 {
		return WSLStatus{Windows: true, Distros: []string{}, Reason: "WSL のディストロがありません"}
	}
	if len(distros) == 0 {
		return WSLStatus{Windows: true, Distros: []string{}, Reason: "WSL 2 のディストロがありません（WSL 1 のみ）"}
	}
	return WSLStatus{Windows: true, Supported: true, Distros: distros}
}

func decodeWSLOutput(b []byte) string {
	if len(b) >= 2 && b[0] == 0xFF && b[1] == 0xFE {
		b = b[2:]
	}
	utf16le := false
	for _, c := range b {
		if c == 0 {
			utf16le = true
			break
		}
	}
	if !utf16le {
		return string(b)
	}
	u := make([]uint16, 0, len(b)/2)
	for i := 0; i+1 < len(b); i += 2 {
		u = append(u, uint16(b[i])|uint16(b[i+1])<<8)
	}
	return string(utf16.Decode(u))
}

func parseWSLList(s string) (v2 []string, total int) {
	lines := strings.Split(strings.ReplaceAll(s, "\r", ""), "\n")
	if len(lines) > 0 {
		lines = lines[1:]
	}
	for _, l := range lines {
		f := strings.Fields(strings.TrimPrefix(strings.TrimSpace(l), "*"))
		if len(f) < 3 {
			continue
		}
		name, ver := strings.Join(f[:len(f)-2], " "), f[len(f)-1]
		if strings.HasPrefix(name, "docker-desktop") {
			continue
		}
		total++
		if ver == "2" {
			v2 = append(v2, name)
		}
	}
	return v2, total
}

// ErrInvalidModel は使用モデルの設定値に許可されない文字が含まれることを示す。
var ErrInvalidModel = errors.New("使用モデルに使えない文字が含まれています（英数字と . _ : [ ] - のみ）")

var modelPattern = regexp.MustCompile(`^[A-Za-z0-9._:\[\]-]*$`)

// ValidateModel は使用モデルの設定値が許可された文字だけかを検査する（空は可）。
func ValidateModel(model string) error {
	if !modelPattern.MatchString(model) {
		return ErrInvalidModel
	}
	return nil
}
