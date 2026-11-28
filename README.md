# 榆桥社区接力赛终点裁决服务

报名台提供分组名单，计时员记录每次交棒的整数秒与候选跑者，终点裁判逐人确认归属，公布员签发可复领的正式成绩。跑者身份按组识别，显示号码原样保留。相同秒值可以对应不同报时，同号时以原报时号识别交棒。

## 运行

使用 Python 3.11 标准库。在项目目录分别运行以下命令。两个角色监听本机地址，使用不同的 SQLite 文件。每次启动会创建缺少的表并保留现存录入、结局和成绩。`--peer-port` 指向另一个角色。

```sh
python3 -B -m operations.http event --database event.sqlite3 --port 8101 --peer-port 8102
python3 -B -m operations.http review --database review.sqlite3 --port 8102 --peer-port 8101
```

完整回归与样例重放各自启动本机服务，使用测试临时目录中的独立库。

```sh
python3 -B check_project.py
python3 -B -m unittest tests.test_workflow.WorkflowTests.test_sample_races
```

`.pointwise-runtime.json` 提供验证、样例演示和成对启动入口。成对启动使用临时库，从赛事角色的 `/ready` 探查启动状态，标准输出给出两个角色的访问地址。

## JSON HTTP 接口

POST 请求体为 JSON 对象，GET 参数放在查询字符串。组号、跑者身份、显示号码、报时号和请求号是非空字符串。ID 区分大小写。勘误号、裁定号、公布号分别在各自业务类型内唯一。候选为非空的组内身份数组，按集合解释。

| 接口 | 角色与路径 | 参数及结果 |
| --- | --- | --- |
| I1 | 赛事 POST `/entries` | `group_id, runner_id, display_number`，登记一个草稿成员 |
| I1 | 赛事 POST、GET `/rosters` | `group_id`，封定或读出 `members` 和预计交棒数 `expected` |
| I2 | 赛事 POST `/timing`，GET `/state` | `group_id`，开启窗口或读取 `phase` |
| I2 | 赛事 POST、GET `/cutoffs` | `group_id`，固定或读取 `observation_ids` |
| I3 | 赛事 POST `/observations` | `group_id, observation_id, seconds, candidates`，写入并返回原报时 |
| I3 | 赛事 GET `/observations` | `group_id`，列出 `observations`。可附 `observation_id` 读取一条 |
| I4 | 赛事 POST `/amendments` | `request_id, group_id, observation_id, candidates`，提交或续办勘误 |
| I4 | 赛事 GET `/amendments` | `request_id`，查看待查状态或领取原结局 |
| I5 | 裁判 GET `/sheets` | `group_id`，取得原观测、正式候选、可行示例和已成立裁定 |
| I5 | 裁判 POST `/decisions` | `request_id, group_id, observation_id, runner_id`，提交人工裁定 |
| I5 | 裁判 GET `/decisions` | `request_id`，领取该笔裁定的原结局 |
| I6 | 赛事 GET `/handover` | `group_id`，取得待查原号、已知勘误结局、已成立裁定和仍待裁定的报时 |
| I7 | 赛事 POST `/publications` | `group_id, publication_id`，公布并结场，或复领同号成果 |
| I7 | 赛事 GET `/publications` | `publication_id`，领取冻结成绩和公布首执 |

同参原报时在封窗后仍可复领。报时数达到名册应收数后停止接纳新号，随后可提交截点。未到齐的截点返回 `409 observations_incomplete`，窗口保持开放。已完成的封定、开窗请求和截点可按组重取。原始候选和原秒值一直可查。`/sheets` 的 `candidates` 是当前正式候选，`observations` 保留原报时。内部接口供两端在受信本机环境中交接。

裁判校样用二部图完整匹配判断是否存在覆盖全组的归属。校样给出的 `assignment` 是一个确定性示例。初录无解时返回 `needs_evidence` 和空示例，可提交能恢复完整归属的勘误。举例，A10 可归 P 或 Q、A12 仅可归 P 时，完整归属是 A10 归 Q、A12 归 P。公布采用已持久化的逐人裁定。缺一项时返回 `409 decisions_incomplete`，补齐后可沿用原公布号。

已核实的裁定及勘误用 `200 accepted` 返回 `receipt`。已核实的相容性冲突返回 `409 conflict`。候选改动和人工绑定均须与已成立事项保有完整归属。一个报时仅持有一笔正式裁定。勘误暂无法核实时返回 `202 pending`，交班可定位其原号。GET 可以核回已确定的结局。对仍未确定的登记可用相同 POST 续办。收到成功或冲突后，同号同参返回原结局，异参返回 `409 request_mismatch`。非法输入是 400，未找到的原记录或原号是 404。裁判不可达时，结场前的新公布可返回 503。已冻结成果仍可读。

每组有一份正式公布成果。成绩以原整数秒升序排列，同秒按原报时号升序，每行含 `runner_id, observation_id, seconds, decision_id`。读取旧公布号时会返回先前保存的逐行内容、顺序及首执。`samples` 中的两个组分别演示单候选与同秒歧义报时，样例命令会运行实际匹配、逐人裁定及公布。

## 事故对照

G 组的 A10、A12 初始候选都是 P、Q。J10 把 A10 判给 P，E1 将 A12 的候选改为仅 P。先办 J10 时，E1 应返回冲突且没有首执。接着可把 A12 判给 Q 并公布，成绩保留 A10 和 A12 各自的原秒值及裁定号。先办 E1 时，J10 应返回冲突，此时可把 A10 判给 Q。

```sh
python3 -B -m unittest tests.test_review.ReviewTests.test_v5_conflict_preserves_evidence
python3 -B -m unittest tests.test_review.ReviewTests.test_v5_reverse_order
```

`tests/test_review.py` 中的 V6 对照分别扣留送往裁判的请求或裁判返回的回包，按原号查看能否继续办理或取得原结局。E1 未核回时，将 A12 判给 P 在两种结局下都相容。A10、A12 的原报时应始终可查。
