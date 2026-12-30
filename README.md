# Company research agent

Name a company or ask a question about one. The agent reads the company's filings, stock exchange announcements, market data and news, and writes one report that names its sources.

I built it with Claude Code on 4 November 2026 and have used it privately since then. This public copy was uploaded on 30 December 2026. It runs on the Claude API and Python.

## Why it works this way

The facts about one company are spread over many places, so the first job is to collect them. The second job is harder: a person has to be able to trust the report. Most of the design is about that.

| What could go wrong | What the agent does |
|---|---|
| A language model can make up a number | Its instructions say that every number must come from a tool result or a named source. For US companies it also compares the market data with the figures filed with the regulator |
| It could keep searching and never write | It has 30 steps. When they run out, the tools are switched off, and it has to write with what it has and say what it could not verify |
| A quarterly filing is too long to read whole | The reading tool can search a document and return only the text around a keyword |
| A source can be down | The tool returns the error, so the report can say what is missing |
| The cost is easy to lose sight of | Every report ends with the number of tokens and an estimate of the cost. Five full reports cost between US$0.64 and US$3.17 |

The rule about numbers is an instruction, not a guarantee. That is why the sources are in the report: the figures that matter still need to be checked by a person.

## See a result

[A daily brief](examples/daily-brief.md) shows what reached my phone on 29 December 2026.

[Three questions about one quarterly filing](examples/nvidia-10q-questions.md) shows what comes back. The figures in it were checked against the filing on 30 December 2026.

## How it runs

1. You type a company or a question.
2. Claude decides which of the 13 tools to call, and it can call several at the same time. It can also search the web.
3. It reads what comes back, and opens the filing or announcement when a headline is not enough.
4. It writes the report in English with a short summary in Chinese, and saves it as a file.

A second, smaller part checks a list of companies once a day and sends a short brief to my phone on WhatsApp. Telegram works too. It uses fixed rules, so it needs no AI and costs nothing: a large price move, a results date coming up, or a new filing or announcement.

## Try it

You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env        # then add your own Claude API key
```

These two work without a key:

```bash
uv run invagent quote MSFT
uv run invagent monitor
```

These use the Claude API, and you pay for them:

```bash
uv run invagent research MSFT
uv run invagent ask "What does the latest 10-Q of MSFT say about its largest customers?"
uv run invagent chat
```

## Tests

```bash
uv run --extra dev python -m pytest
```

The tests need no key and no internet. They check, for example, that the agent still writes an answer after the steps run out.

## Where things are

```
invagent/research.py   the agent: its instructions, the step limit and the cost estimate
invagent/tools.py      the 13 tools that Claude can call
invagent/data/         one file for each source: prices, SEC, ASX, crypto, news, documents
invagent/monitor.py    the daily check of a list of companies
config/watchlist.yaml  a sample list
tests/                 eight tests
```

Apart from that one brief, my own list of companies, saved reports and settings are not included.

## Limits

- Prices come from Yahoo Finance and are delayed. The Yahoo and ASX connections are unofficial, so they can stop working without notice. Check the terms of each source before you use it for more than personal study.
- WhatsApp messages go through CallMeBot, a free service that is not part of WhatsApp. The text passes through it, so do not send anything private.
- Some news sites block automated readers, so the agent sometimes has only the headline.
- It is a research tool. Nothing it writes is financial advice.

Yunshu Gao
