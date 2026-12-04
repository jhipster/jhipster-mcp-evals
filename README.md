# jhipster-mcp evals

Can an AI agent with [jhipster-mcp](https://github.com/jhipster/jhipster-mcp) build real JHipster apps from a plain-language request? Each eval here is one use case: an app from a published tutorial, described the way a developer would ask for it. The runner gives the request to Claude Code several times and checks each result against the tutorial's original JDL. Then it builds and tests the app.

These evals run on your machine with your own Claude credentials. No keys are stored in this repo or in GitHub.

## Use cases

| Eval | The app | What it covers |
|---|---|---|
| `flickr2-react` | Photo gallery from [Integrate React Native and Spring Boot Securely](https://developer.okta.com/blog/2022/10/12/integrate-react-native-and-spring-boot-securely) and [Full Stack Java with React, Spring Boot, and JHipster](https://developer.okta.com/blog/2021/11/22/full-stack-java) | React monolith, OAuth 2.0, English and Spanish, image blobs, relationships to User, mixed pagination |
| `blog-angular` | Blog from the [Ultimate JHipster Workshop](https://github.com/oktadev/ultimate-jhipster-workshop) | Angular monolith, JWT, English and Spanish, min lengths, many-to-many, infinite scroll |
| `space-angular` | Space app from [Build a Secure Micronaut and Angular App with JHipster](https://developer.okta.com/blog/2020/08/17/micronaut-jhipster-heroku) | Angular monolith, OAuth 2.0, an enum, one-to-one, LocalDate |
| `reactive-microservices` | [Reactive Java Microservices with Spring Boot and JHipster](https://developer.okta.com/blog/2021/01/20/reactive-java-microservices) | Vue gateway, Neo4j and MongoDB microservices, Eureka, Gradle, Docker Compose |
| `micro-frontends` | [Micro Frontends for Java Microservices](https://developer.okta.com/blog/2022/10/10/micro-frontends-java-microservices) | React micro frontends, Consul, Docker Compose, and Kubernetes |
| `21points-create` | 21-Points Health from [The JHipster Mini-Book](https://www.infoq.com/minibooks/jhipster-mini-book/) | Angular monolith, JWT, Gradle, Elasticsearch, English and French, four entities that belong to a User |

These evals change one of the apps above, which their setup generates first, or run one of jhipster-mcp's MCP prompts:

| Eval | Starts from | What it covers |
|---|---|---|
| `flickr2-add-entity` | flickr2 | Adding a Comment entity that belongs to an existing entity (Photo) and to User, with pagination, through `import_jdl`, `add_entity`, or `add_relationship`. Then `./mvnw verify`. |
| `blog-add-audit-fields` | the workshop blog | The `add_audit_fields` prompt for Entry and Blog: reading the project's model, a dry run, the four audit fields on each, and no changes to Tag's files |
| `space-scaffold-prompt` | an empty folder | The `scaffold_crud_monolith` prompt for the space app, which adds pagination, a service class, and MapStruct DTOs to every entity |
| `flickr2-to-microservices` | flickr2 | The `monolith_to_microservices` prompt: reading `jhipster://project/jdl`, `validate_jdl`, a dry run, then a gateway and a `gallery` microservice that owns Album, Photo, and Tag. The monolith must not change. |
| `flickr2-ci-github` | flickr2 | `generate_ci_cd` for GitHub Actions: a valid workflow, and no other file changes |
| `flickr2-upgrade-preview` | flickr2, generated with JHipster 9.3.0 | Read-only: what upgrading to 9.4.0 would change, from `upgrade_advisor` or `preview_upgrade`, with no file changes and an answer that names every file the upgrade would change |
| `reactive-microservices-deploy` | the reactive microservices, without their deployment | `generate_deployment` for Docker Compose: a valid `docker-compose.yml` that uses the apps' Eureka (JHipster 9.4 defaults deployments to Consul), and no changes to the apps |
| `21points-add-preferences` | 21-Points, without Preferences | Adding Preferences (an enum, one-to-one to User) to entities in the pre-JHipster 8 format, whose User relationships aren't marked as built in, as in the book's app |
| `21points-pagination` | 21-Points, without pagination | Adding pagination to three entities in the same pre-JHipster 8 format |

Each eval folder has:

- `eval.toml`: the use case, any setup commands, the request (or an MCP prompt and its arguments), the tool calls to expect, and the checks
- `expected.jdl`: the JDL to compare with what Claude built. For a tutorial app, it's the tutorial's JDL. Its header comment names the source and anything changed for the current JHipster. Evals that only check that files didn't change (`flickr2-ci-github` and `flickr2-upgrade-preview`) don't have one.
- `seed.jdl`, for evals that change an existing app: a copy of the source app's `expected.jdl` that setup generates before Claude starts

## Setup

You need Node 20+, Java 21, Docker, Python 3.14+, Claude Code, and JHipster on your `PATH` (`npm install -g generator-jhipster`).

```bash
npm install
```

Trials run Claude Code, so they need a way to sign in. Nobody needs an Anthropic API key: a Claude subscription works. The simplest way is to run with `--inherit-config`, which uses the Claude Code you're already signed in to. Your user settings aren't loaded, and only jhipster-mcp is attached:

```bash
./run.py space-angular --inherit-config
```

To keep trials apart from your own Claude Code config, give the runner credentials in your environment instead:

- `CLAUDE_CODE_OAUTH_TOKEN`, a Claude subscription token from `claude setup-token`
- `ANTHROPIC_API_KEY`, an API key, billed to your API account

On macOS you can keep the token in your keychain instead:

```bash
claude setup-token
security add-generic-password -a "$USER" -s jhipster-mcp-evals -w
```

## Run

```bash
./run.py space-angular                          # 5 trials with Sonnet against jhipster-mcp@1.0.0
./run.py space-angular --trials 10 --model claude-opus-5-5
./run.py flickr2-upgrade-preview --judge-model claude-opus-5-5  # grade answers with a different model
./run.py all --trials 3                         # every eval, one after another
./run.py 'flickr2-*' blog-angular               # several evals (quote patterns so your shell doesn't expand them)
./run.py space-angular --server ../jhipster-mcp # test a local checkout or PR branch (run npm run build first)
./run.py space-angular --reference <dir>        # skip Claude and check an existing workspace, to test the checks
./run.py flickr2-ci-github --reference <dir> --before <dir>  # for checks that compare with the workspace before the change
```

With more than one eval, they run one after another, each with its own report, and `runs/summary-<time>.md` gets a table of every eval's pass rate, cost, and report. It's rewritten after each eval, so you can check a long run as it goes. If one eval's setup fails, the rest still run. A full `all` run builds and tests every app, so it can take hours, and at 5 trials it starts 75 Claude sessions.

Each trial gets an empty workspace and a clean Claude Code config, so your CLAUDE.md, memory, and other MCP servers don't affect it. Claude can use jhipster-mcp and read or write files. It can't run `jhipster` directly, so the app has to come from the server.

## Self-test

`selftest.py` checks the evals themselves, without Claude or credentials. For each eval, it runs the setup commands in an empty folder, generates the apps in `expected.jdl`, and checks that `check.py matches` accepts them. It doesn't build the apps.

```bash
./selftest.py                  # every eval
./selftest.py space-angular    # one or more evals
```

GitHub Actions runs it on every push and pull request, and weekly, so a JHipster change that breaks an eval shows up there. To try another JHipster version, run the Self-test workflow by hand and give it a `generator-jhipster` version. The workflow has no secrets and never runs Claude.

## Reading a report

`runs/<eval>/<time>/report.md` starts with the pass rate, the model you asked for, and the models that answered. A table follows with one row for each expected step and check and one column for each trial. The last rows are each trial's tokens and cost, counting subagents. Input tokens include cache reads, and with a Claude subscription the cost is an estimate at API prices. Failed trials are listed below the table, with the steps they missed, the checks that failed, any tools Claude was refused, and Claude's last message. Each trial's logs, tool calls (`claude.jsonl`), and workspace path are in its `trial-N/` folder.

```
# space-angular: 4/5 trials passed

| | Trial 1 | Trial 2 | Trial 3 | Trial 4 | Trial 5 | Pass rate |
|---|---|---|---|---|---|---|
| Step: generated the app with create_app_from_jdl | pass | pass | pass | pass | pass | 5/5 |
| Check: config and entities match the original app | pass | pass | **FAIL** | pass | pass | 4/5 |
| Check: ./mvnw verify passes (backend and frontend tests) | pass | pass | pass | pass | pass | 5/5 |
| Tokens (in / out) | 69k / 1k | 69k / 1k | 89k / 1k | 69k / 996 | 69k / 1k | total 365k / 5k |
| Cost | $0.06 | $0.06 | $0.06 | $0.06 | $0.06 | total $0.31 |
```

## How the checks work

- **Steps** come from Claude's tool calls, in order. Other calls may come between them. A call that returned an error doesn't count. A step can list alternative tools, such as `tool = ["upgrade_advisor", "preview_upgrade"]`.
- **`check.py matches`** generates the eval's `expected.jdl` with your JHipster (cached after the first run). It then compares each app's `.yo-rc.json` config and `.jhipster/*.json` entities with what Claude built: fields, types, validations, enum values, relationships, display fields, pagination, DTOs, services, and microservice assignment. A relationship to an entity other than User or Authority that's marked `with builtInEntity` counts as a difference, since it compiles but isn't what was asked for. Any difference is printed. `--config KEY,KEY` compares only those config keys, and `--app NAME=KEY,KEY` compares only those keys for one app and skips its entities, for when the request leaves the rest open.
- **`check.py unchanged`** compares the workspace with the snapshot the runner takes after setup (`{out}/before.json`) and lists every file that changed. `--only GLOB` and `--except GLOB` narrow it to some files.
- **`check.py upgrade-diff`** works out what regenerating an app with another JHipster version would change, the way jhipster-mcp's `preview_upgrade` does: it regenerates a copy of the app's `.yo-rc.json` and `.jhipster/` in a temp folder and compares the files. **`check.py names`** then checks that Claude's answer names every one of those files. Answers shorten paths and often drop extensions, so a file counts as named when its name without the extension appears (`UserServiceIT` for `src/test/java/.../UserServiceIT.java`). The answer is `{out}/answer.txt`, so these checks need a real trial and fail with `--reference`.
- **Build checks** run the generated app's own build and tests.
- **The model** that answered has to be the one Claude Code asked for. An endpoint can answer with a different model than the one requested, so the runner reads the model from each of Claude's replies, leaving out subagents', and fails the trial without running its checks when one doesn't match. That way results never end up under the wrong model's name.
- **The judge**, for evals with a `[judge]` table, grades Claude's final answer when a check can't say whether it's any good. It runs in a separate Claude Code session that never saw the trial and has no tools. It gets the request, the answer, the trial's tool calls and what they returned, the eval's `criteria`, and optionally a `reference` file a check wrote, such as the real list of changes. It returns a score from 1 to 5, a one-sentence reason, one suggestion for the answer, and one for jhipster-mcp (or `none` when the server did its part), as JSON checked against a schema. A score of 3 or more passes. The report shows each trial's score, reason, and suggestion, then lists the suggestions for jhipster-mcp with the trials that gave them, and its cost includes the judge's. `--judge-model` picks the model, which defaults to `--model`. Judges don't run with `--reference`.

## Add an eval

1. Create `evals/<name>/` with an `expected.jdl` from the tutorial's repo.
2. Write the request in `eval.toml` the way a developer would ask for the app. Name every field, type, validation, and relationship that `check.py matches` compares. Use `{workspace}` for the trial's directory.
3. To test an MCP prompt instead of a plain request, set `prompt = "<name>"` and put its arguments in an `[args]` table.
4. To change an existing app, copy its `expected.jdl` to `seed.jdl` and generate it in `setup`, a list of shell commands run in the empty workspace. `{workspace}` and `{eval}` (the eval's folder) are filled in.
5. Run `./selftest.py <name>` to check that setup and `expected.jdl` generate and that `matches` accepts the result.
6. Run `--reference` against an app generated from `expected.jdl`. If it fails, the checks are wrong. Then run it against an app without the change, and check that `matches` fails. For `unchanged` checks, add `--before <dir>` with the workspace as setup left it.
7. When the answer matters and a check can't grade it, add a `[judge]` table with a `name`, `criteria` (what each score from 1 to 5 means), and optionally a `reference`, a file one of the checks writes, such as `{out}/upgrade-diff.json`.
8. Commands in `eval.toml` are Python format strings, so write a literal `{` or `}` as `{{` or `}}`.
