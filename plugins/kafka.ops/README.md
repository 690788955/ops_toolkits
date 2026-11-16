# Kafka 运维工具插件

基于 Kafka 安装包自带 CLI 的运维插件，提供连接检查、topic 管理、topic/broker 配置查询、topic 动态配置变更、消费组查询和本机 Kafka 服务控制。脚本不连接 ZooKeeper，也不引入 Kafka 客户端 SDK。

## 工具与确认策略

只读和变更入口分离，避免只读巡检也被强制确认：

| 工具 ID | 能力 | `confirm.required` |
|---|---|---|
| `kafka.ops.connection` | 调用 broker API versions 检查连接与协议能力 | `false` |
| `kafka.ops.topic` | `list` / `describe` | `false` |
| `kafka.ops.topic_write` | `create` / `delete` / `partitions`（增加分区） | `true` |
| `kafka.ops.config` | describe topic 或指定 broker ID 的配置 | `false` |
| `kafka.ops.config_write` | topic 配置 `set` / `unset` | `true` |
| `kafka.ops.group` | 消费组 `list` / `describe` | `false` |
| `kafka.ops.service` | 本机服务 `status` | `false` |
| `kafka.ops.service_write` | 本机服务 `start` / `stop` / `restart` | `true` |

五个题目指定的基础工具 ID 均保留；三个 `_write` 工具复用同一动作脚本，但在框架层精确启用变更确认。直接绕过 `opsctl` 执行脚本不会触发框架确认，因此生产环境应通过 `opsctl`、受控 Web UI 或受控工作流执行。

## 前置依赖

- Bash，以及 Kafka 安装包 `bin/` 中的 Unix shell CLI：
  - `kafka-broker-api-versions.sh`
  - `kafka-topics.sh`
  - `kafka-configs.sh`
  - `kafka-consumer-groups.sh`
- 目标 Kafka 集群已启用并允许当前客户端访问 `bootstrap-server`。
- 服务控制依赖本机 `systemctl` 或 SysV `service`，并需要相应服务管理权限。
- 单元测试需要 Python 3（仅标准库）和 Bash；测试不依赖 Kafka、Java 或第三方 Python 包。

当前脚本不调用 Kafka Windows `.bat` 文件。生产执行环境应提供上述 `.sh` CLI；本仓库的 Windows 开发机可使用 Git Bash 做离线测试。

## 版本无关策略

插件不声明、下载或硬编码 Kafka/Scala 版本。CLI 查找顺序为：

1. `kafka_bin` 指定的目录；
2. `kafka_home` 下的 `bin/`；
3. 当前 `PATH`。

`kafka_bin` 优先级最高，便于同一操作机存在多套 Kafka 安装时显式选择。所有集群操作使用 `--bootstrap-server`，不使用旧版 ZooKeeper 连接参数。请求参数只采用对应 Kafka CLI 的通用选项；实际可用动作、配置键和协议能力仍以目标安装包及集群为准。例如，过旧且不支持 bootstrap-server 或 `--timeout` 的 CLI 会自行返回错误，本插件不会静默改装其他命令。

建议让 CLI 与集群版本保持兼容，并先执行 `kafka.ops.connection`。`partitions` 只把目标分区总数交给 Kafka CLI；减少分区会由 Kafka 拒绝。

## 连接与安全配置

### bootstrap-server 与超时

`bootstrap_server` 支持单个地址或逗号分隔列表，例如 `broker1:9092,broker2:9092`。`timeout` 为毫秒，允许范围 1000～3600000，默认 30000；框架自身的工具 `timeout` 还会限制整个进程的运行时间。

### SASL / SSL

SASL、SSL、JAAS 和证书配置统一放在 Kafka client properties 文件中，通过 `command_config` 传入。插件会为所有 broker CLI 调用追加：

```text
--command-config <command_config 文件路径>
```

配置文件应由管理员预先部署到插件目录之外，例如 `/etc/kafka/ops-client.properties`，并限制权限：

```bash
chmod 600 /etc/kafka/ops-client.properties
chown root:root /etc/kafka/ops-client.properties   # 按实际执行账号调整
```

不要把真实凭据提交到仓库、写入 README、放入工具示例或另设密码 CLI 参数。脚本只检查该路径是存在且可读的文件，不读取或打印文件内容；文件权限、密钥轮换和证书保护由部署方负责。

### 参数与秘密保护

- 所有外部命令都用 Bash 数组构造并以 `"${CMD[@]}"` 执行，动作来自固定分支，不执行用户提供的整条命令。
- topic、group、broker ID、分区数、副本因子、超时、服务名和配置键均在调用 CLI 前校验。
- `config_value` 在清单中标记为 `sensitive: true`。`set` 要求非空，最长 4096 字符，不允许换行或逗号，避免一个 `--add-config` 参数被解释为多项配置。
- 配置写入不会主动打印配置值；Kafka CLI 的合并输出也会先替换该值再显示，失败时同样脱敏并保留退出码。
- `unset` 只接受配置键，不需要配置值。Kafka 是否允许某个键及其取值仍由集群校验。

## 使用示例

以下示例假设 `kafka_bin=/opt/kafka/bin`。也可以改用 `kafka_home=/opt/kafka`，或省略两者并配置 `PATH`。

### 连接与只读巡检

```bash
./bin/opsctl.exe run tool kafka.ops.connection \
  --set bootstrap_server=broker1:9092 \
  --set kafka_bin=/opt/kafka/bin \
  --set command_config=/etc/kafka/ops-client.properties \
  --no-prompt

./bin/opsctl.exe run tool kafka.ops.topic \
  --set action=list --set bootstrap_server=broker1:9092 \
  --set kafka_bin=/opt/kafka/bin --no-prompt

./bin/opsctl.exe run tool kafka.ops.topic \
  --set action=describe --set topic=orders.v1 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin --no-prompt

./bin/opsctl.exe run tool kafka.ops.group \
  --set action=describe --set group=orders-workers \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin --no-prompt
```

### Topic 变更

```bash
# 创建 topic（交互确认）
./bin/opsctl.exe run tool kafka.ops.topic_write \
  --set action=create --set topic=orders.v1 \
  --set partitions=6 --set replication_factor=3 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin

# 将分区总数增加到 12（交互确认）
./bin/opsctl.exe run tool kafka.ops.topic_write \
  --set action=partitions --set topic=orders.v1 --set partitions=12 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin

# 删除 topic（交互确认，高风险）
./bin/opsctl.exe run tool kafka.ops.topic_write \
  --set action=delete --set topic=orders.v1 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin
```

### 配置查询与变更

```bash
# topic 配置
./bin/opsctl.exe run tool kafka.ops.config \
  --set entity_type=topic --set topic=orders.v1 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin --no-prompt

# broker 0 的配置
./bin/opsctl.exe run tool kafka.ops.config \
  --set entity_type=broker --set broker_id=0 \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin --no-prompt

# 设置 topic 配置（交互确认；请把 <新值> 替换为实际值）
./bin/opsctl.exe run tool kafka.ops.config_write \
  --set action=set --set topic=orders.v1 \
  --set config_key=retention.ms --set config_value=<新值> \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin

# 删除动态配置覆盖，恢复集群默认值（交互确认）
./bin/opsctl.exe run tool kafka.ops.config_write \
  --set action=unset --set topic=orders.v1 --set config_key=retention.ms \
  --set bootstrap_server=broker1:9092 --set kafka_bin=/opt/kafka/bin
```

### 本机服务控制

```bash
./bin/opsctl.exe run tool kafka.ops.service \
  --set service_name=kafka --set service_manager=auto --no-prompt

./bin/opsctl.exe run tool kafka.ops.service_write \
  --set action=restart --set service_name=kafka --set service_manager=systemctl
```

## 风险提示

- **删除 topic 不可逆**：可能造成永久数据丢失。执行前确认删除策略、备份和下游依赖。
- **增加分区不可缩减**：分区增加会影响 Key 分区映射、消费并行度和存储；不会自动重平衡已有数据。
- **动态配置影响面大**：保留期限、清理策略、flush 等配置可能引发数据提前删除、容量或性能变化。先 describe 留存基线。
- **服务停止/重启会中断流量**：可能触发 Leader 切换、副本下线和客户端重连。多 broker 集群也应逐台操作并检查副本健康。
- **权限最小化**：Kafka client 配置和服务管理账号只授予必要权限；不要把生产凭据放入插件包。
- **确认边界**：`confirm` 是框架保护，不替代变更审批。不要绕过框架直接执行写脚本，也不要把写工具放入未经确认的工作流。

## 离线测试

```bash
bash -n plugins/kafka.ops/scripts/*.sh
python3 -m unittest discover -s plugins/kafka.ops/tests -v
./bin/opsctl.exe validate
```

测试用 `tests/fake_cli.sh` 冒充全部 Kafka CLI 和服务管理命令，以 NUL 分隔记录实际 argv，覆盖动作映射、路径含空格、command-config 传递、失败退出码、非法输入拒绝及配置值脱敏。测试 PATH 指向临时目录，不连接真实 Kafka，也不操作真实服务。
