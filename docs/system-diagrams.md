# AZILE システム図

現在の `main` の構成を示します。ルール値の正本は `data/*.yaml` です。図中の説明は実装の読み取り用であり、値や振る舞いを変えたときはコード・テスト・図を一緒に更新してください。

## 1. 構成図

リポジトリ内の主な責務と、実行時に使うデータの位置です。

```mermaid
flowchart TB
    User[聞き手] --> Browser[Webブラウザ]
    Browser --> App[app.py<br/>Streamlit画面]
    App --> Session[azile/session.py<br/>Session・1送信の統合]

    subgraph Core[azile/ 対話エンジン]
        Classifier[classifier.py<br/>文分割・分類]
        Dialogue[dialogue.py<br/>信頼度・感情・段階]
        Responder[responder.py<br/>相談者の返答]
        Evaluator[evaluator.py<br/>採点・フィードバック]
        KnowledgeLoader[knowledge.py<br/>YAML読込]
        Knowledge[Knowledge<br/>共通ルール・選択シナリオ]
        Models[models.py<br/>共有データ型]
    end

    Session --> Classifier
    Session --> Dialogue
    Session --> Responder
    Session --> Evaluator
    Session --> Models
    KnowledgeLoader --> Knowledge
    Knowledge --> Session
    KnowledgeLoader --> App

    subgraph Data[data/ ルール・シナリオ]
        Keywords[keywords.yaml]
        DialogueYaml[dialogue_rules.yaml]
        EvaluationYaml[evaluation_rules.yaml]
        ScenarioYaml[scenarios/*.yaml]
    end

    Keywords --> KnowledgeLoader
    DialogueYaml --> KnowledgeLoader
    EvaluationYaml --> KnowledgeLoader
    ScenarioYaml --> KnowledgeLoader

    Janome[Janome形態素解析] --> Classifier
    App --> Result[対話画面・評価画面]
    Evaluator --> Result

    subgraph Quality[品質確認]
        UnitTests[tests/test_*.py]
        Fixtures[tests/cases/*.yaml]
        CI[GitHub Actions<br/>Python 3.11・3.12]
    end
    UnitTests --> CI
    Fixtures --> UnitTests
```

## 2. アーキテクチャ図

画面は `Session` の公開操作を呼び、`Session` が分類・状態更新・返答・評価をつなぎます。モジュール間のデータ契約は `azile/models.py` です。

```mermaid
flowchart LR
    subgraph Presentation[プレゼンテーション層]
        Browser[ブラウザ]
        UI[app.py<br/>ホーム・設定・対話・評価]
        Browser <--> UI
    end

    subgraph Application[アプリケーション層]
        Session[Session<br/>1送信の処理・Turn記録]
        Knowledge[Knowledge<br/>共通ルールの読込]
    end

    subgraph Domain[対話ドメイン]
        Classifier[Classifier<br/>Janome＋キーワード<br/>順序付きsegments]
        Dialogue[DialogueManager<br/>文ごとの状態変化]
        Responder[Responder<br/>話題・信頼度・感情から返答]
        Evaluator[Evaluator<br/>segment単位採点<br/>Turn単位フィードバック]
    end

    Models[(models.py<br/>Classification・Turn<br/>ConsultantState・EvaluationResult)]

    subgraph Rules[YAMLデータ]
        Keywords[keywords.yaml]
        DialogueRules[dialogue_rules.yaml]
        EvalRules[evaluation_rules.yaml]
        Scenarios[scenarios/*.yaml]
    end

    UI -->|Session開始・send・evaluate| Session
    Session --> Classifier
    Session --> Dialogue
    Session --> Evaluator
    Keywords --> Knowledge
    DialogueRules --> Knowledge
    EvalRules --> Knowledge
    Knowledge --> Session
    Scenarios -->|選択候補を読む| UI
    Session -->|共通ルール・選択シナリオを渡す| Responder
    Session -.共有型を受け渡す.-> Models
    Classifier -.-> Models
    Dialogue -.-> Models
    Responder -.-> Models
    Evaluator -.-> Models
```

### 1回の送信での責務

- Classifierは発話を文（segment）に分割し、文ごとの主ラベル・検出ラベル・キーワード根拠を付けます。
- DialogueManagerは各segmentを入力順に適用します。「その他」の減点は、発話全体が「その他」の場合に1送信につき最大1回です。
- Responderは各segmentに対して、直前・直後の状態とシナリオの事実・反応文を使って返答を作ります。
- Sessionは複数segmentの処理後に、ユーザーの1送信を1つのTurnとして記録します。
- Evaluatorはsegmentを採点単位にし、発話別フィードバックを含むTurn番号を記録します。

## 3. 遷移図

画面の移動と、対話中にsegmentを処理してから評価へ進む流れを示します。相談者の段階判定の閾値・境界条件は[相談者の内部状態と段階の遷移](dialogue_state.md)を参照してください。

```mermaid
flowchart TD
    Home[ホーム] -->|練習を始める| Setup[練習設定]
    Setup -->|シナリオ・モード選択| DialoguePage[対話画面]
    Setup -->|ホームに戻る| Home

    DialoguePage --> Input[聞き手が発話]
    Input -->|空入力| Input
    Input --> Split[文に分割・文ごとに分類]
    Split --> State[文の直前の状態を使って状態更新]
    State --> Stage{段階を再判定}
    Stage -->|信頼度15未満 または感情-60未満| Resistant[反発]
    Stage -->|信頼度75以上 かつ感情20以上| Honest[本音]
    Stage -->|上記以外で信頼度50以上| Opening[打ち明け始め]
    Stage -->|その他| Guarded[様子見]
    Resistant --> Reply[シナリオから返答を作る]
    Honest --> Reply
    Opening --> Reply
    Guarded --> Reply
    Reply --> More{同じ送信に次の文がある？}
    More -->|はい| State
    More -->|いいえ| Record[全体を1つのTurnとして記録]
    Record --> Limit{ターン上限に到達？}
    Limit -->|いいえ| Input
    Limit -->|はい| Evaluation[評価画面<br/>総合評価・状態推移・発話別評価]
    DialoguePage -->|1ターン以上・終了を確認| Evaluation
    DialoguePage -->|発話なし、または破棄を確認してやり直す| DialoguePage
    DialoguePage -->|発話なし、または破棄を確認して設定変更| Setup

    Evaluation -->|同じ条件で再挑戦| DialoguePage
    Evaluation -->|別の設定で練習| Setup
    Evaluation -->|ホームに戻る| Home
```

Turnには発話全体の分類（順序付きsegmentsを含む）、相談者の返答、送信前後の状態を記録します。segmentごとの早すぎる助言判定では、DialogueManagerが同じルールで文ごとの状態を再計算します。画面ではターン単位の履歴・状態変化とsegment単位の点数を確認できます。

画面からの空入力は送信されず、Sessionへ直接空発話を渡した場合は入力エラーになります。

このアプリはローカルのStreamlit画面で動き、生成AI・LLMやデータベースを使いません。対話履歴はセッション中のメモリにあり、ページ再読み込み後には残りません。
