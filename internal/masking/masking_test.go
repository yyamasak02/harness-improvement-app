package masking

import "testing"

func TestMask(t *testing.T) {
	m, err := New([]Extra{{Name: "proj", Regex: `PRJ-\d+`}})
	if err != nil {
		t.Fatal(err)
	}
	tests := []struct{ name, in, want string }{
		{"anthropic", "key sk-ant-api03-ABC_def-1 end", "key [MASKED:anthropic-key] end"},
		{"aws", "AKIADUMMYDUMMY012345", "[MASKED:aws-key]"},
		{"ghp", "ghp_abcdef123456", "[MASKED:github-token]"},
		{"github_pat", "github_pat_11AAAA_bbbbbb", "[MASKED:github-token]"},
		{"slack", "xoxb-12345-abcdef", "[MASKED:slack-token]"},
		{"bearer", "Authorization: Bearer abc.def-123", "Authorization: [MASKED:bearer]"},
		{"email", "mail a.b@example.co.jp now", "mail [MASKED:email] now"},
		{"kv colon", "password: hunter2", "password: [MASKED:secret]"},
		{"kv eq", "API_KEY=zzz", "API_KEY=[MASKED:secret]"},
		{"flag 空白区切り", "run --token abc123 now", "run --token [MASKED:secret] now"},
		{"flag 等号", "--api-key=abc123", "--api-key=[MASKED:secret]"},
		{"flag 他の語は対象外", "--tokens 5 --token-limit 3", "--tokens 5 --token-limit 3"},
		{"flag 二重引用符", `--token "abc def" ok`, `--token [MASKED:secret] ok`},
		{"flag 単引用符", `--password 'abc def' ok`, `--password [MASKED:secret] ok`},
		{"flag 等号と引用符", `--api-key="abc def" ok`, `--api-key=[MASKED:secret] ok`},
		{"語中のハイフンは対象外", "max-token 100 and multi-token sequences", "max-token 100 and multi-token sequences"},
		{"接頭辞付きフラグ", "--auth-token abc123 x", "--auth-token [MASKED:secret] x"},
		{"接頭辞付きフラグ等号", "--github-api-key=abc123", "--github-api-key=[MASKED:secret]"},
		{"接頭辞付きフラグ下線", "--my_password abc123 x", "--my_password [MASKED:secret] x"},
		{"エスケープ引用符", `--token "ab\"cd ef" ok`, `--token [MASKED:secret] ok`},
		{"単引用符内のエスケープ", `--token 'ab\'cd ef' ok`, `--token [MASKED:secret] ok`},
		{"kv 引用符つき空白入り", `token: "abc def" ok`, `token: [MASKED:secret] ok`},
		{"kv エスケープ引用符", `token="ab\"cd ef" ok`, `token=[MASKED:secret] ok`},
		{"行頭のフラグ", "--secret abc123", "--secret [MASKED:secret]"},
		{"pem", "x\n-----BEGIN RSA PRIVATE KEY-----\nAAA\n-----END RSA PRIVATE KEY-----\ny", "x\n[MASKED:private-key]\ny"}, // privacy-allow: 検出テスト用のダミー
		{"pem 終端なし", "-----BEGIN PRIVATE KEY-----\nAAA", "[MASKED:private-key]"},                                           // privacy-allow: 検出テスト用のダミー
		{"json 文字列値", `{"token":"abc def"}`, `{"token":"[MASKED:secret]"}`},
		{"json 接頭辞と空白", `{"access_token": "abc", "n": 1}`, `{"access_token": "[MASKED:secret]", "n": 1}`},
		{"json キャメルケース", `{"apiKey":"abc"}`, `{"apiKey":"[MASKED:secret]"}`},
		{"json エスケープ引用符", `{"password":"a\"b c"}`, `{"password":"[MASKED:secret]"}`},
		{"json キー系", `{"client_secret":"abc","secret_key":"def"}`, `{"client_secret":"[MASKED:secret]","secret_key":"[MASKED:secret]"}`},
		{"json 数量のキーは対象外", `{"max_tokens": 5, "max_token": "5"}`, `{"max_tokens": 5, "max_token": "5"}`},
		{"json 別語のキーは対象外", `{"tokens":"abc"}`, `{"tokens":"abc"}`},
		{"キー系フラグ 空白区切り", "run --secret-key abc123 x", "run --secret-key [MASKED:secret] x"},
		{"キー系フラグ 等号", "--private-key=abc123", "--private-key=[MASKED:secret]"},
		{"キー系フラグ 区切り無し", "--apikey abc123", "--apikey [MASKED:secret]"},
		{"キー系フラグ 下線", "--access_key abc123", "--access_key [MASKED:secret]"},
		{"key だけのフラグは対象外", "--key name --monkey 3", "--key name --monkey 3"},
		{"kv キー系", "secret_key=abc123", "secret_key=[MASKED:secret]"},
		{"数量のフラグは対象外", "--max-token 5 --min-token=3 --num_token 2", "--max-token 5 --min-token=3 --num_token 2"},
		{"数量の kv は対象外", "max_token: 5 maxToken=6 token_count=7", "max_token: 5 maxToken=6 token_count=7"},
		{"閉じ引用符なし フラグ", `--token "abc def ghi`, `--token [MASKED:secret]`},
		{"閉じ引用符なし 単引用符", "--password 'abc def\nnext", "--password [MASKED:secret]\nnext"},
		{"閉じ引用符なし kv", "token: \"abc def\nnext", "token: [MASKED:secret]\nnext"},
		{"数量の閉じ引用符なしの後ろのフラグ", `--max-token "5 --token abc123`, `--max-token "5 --token [MASKED:secret]`},
		{"数量の閉じ引用符なしの後ろの kv", `max_token: "5, token=abc123`, `max_token: "5, token=[MASKED:secret]`},
		{"数量の kv に続く kv", "max_token=5,token=abc123", "max_token=5,token=[MASKED:secret]"},
		{"json 閉じ引用符なし", `{"token":"abc def`, `{"token":"[MASKED:secret]"`},
		{"json 数値の値", `{"token": 12345, "n": 1}`, `{"token": "[MASKED:secret]", "n": 1}`},
		{"json 数量のキーの数値は対象外", `{"max_token": 5}`, `{"max_token": 5}`},
		{"キャメルケースのフラグ", "--myToken abc --accessToken=def --myApiKey ghi", "--myToken [MASKED:secret] --accessToken=[MASKED:secret] --myApiKey [MASKED:secret]"},
		{"キャメルケースの数量フラグは対象外", "--maxToken 5", "--maxToken 5"},
		{"ハイフン始まりの値 空白区切り", "--token -abc123 x", "--token [MASKED:secret] x"},
		{"ハイフン始まりの値 等号", "--token=-abc123 x", "--token=[MASKED:secret] x"},
		{"値の無いフラグの次のフラグは伏せない", "--token --verbose", "--token --verbose"},
		{"頭字語と数量の語", "HTTPMaxToken=5 tokenHTTPCount=6 MAXToken=7", "HTTPMaxToken=5 tokenHTTPCount=6 MAXToken=7"},
		{"頭字語と秘密の語", "HTTPToken=abc", "HTTPToken=[MASKED:secret]"},
		{"数量の語を接頭辞に持つ名前は伏せない（受け入れた判断）", "--total-access-token abc", "--total-access-token abc"},
		{"閉じ引用符なし フラグ CRLF", "--token \"abc def\r\nnext", "--token [MASKED:secret]\r\nnext"},
		{"閉じ引用符なし kv CRLF", "token: 'abc def\r\nnext", "token: [MASKED:secret]\r\nnext"},
		{"閉じ引用符なし json CRLF", "{\"token\":\"abc def\r\nnext", "{\"token\":\"[MASKED:secret]\"\r\nnext"},
		{"custom", "see PRJ-42", "see [MASKED:proj]"},
		{"何も無し", "ふつうの文章", "ふつうの文章"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := m.Mask(tt.in); got != tt.want {
				t.Fatalf("got %q want %q", got, tt.want)
			}
		})
	}
}

func TestInvalidExtra(t *testing.T) {
	if _, err := New([]Extra{{Name: "x", Regex: "("}}); err == nil {
		t.Fatal("エラーになるべき")
	}
}
