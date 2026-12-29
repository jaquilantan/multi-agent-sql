# Three AI agents, one question

Can a team of AI agents turn plain English into a working database query better than one AI call? On 30 benchmark questions, three agents got 16 right and one call got 12, for three cents more in total.

![Four pages of the deck](report/preview.png)

**[See the deck (PDF)](report/Three_Agents_One_Question.pdf)**

## How it works

1. **Selector** keeps only the tables that matter.
2. **Decomposer** breaks the question into steps and writes the SQL.
3. **Refiner** steps in only if the query fails. It reads the database's error and repairs the query.

## Try it

You only need Python 3 for the replay. It uses saved AI answers and runs the SQL for real.

```bash
python demo.py --replay
```

To ask Claude live:

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your-key
python demo.py
```

## Results

| Setup | Correct out of 30 | Cost for all 30 |
|---|---|---|
| One call | 12 | $0.06 |
| One call, vote of five | 15 | $0.29 |
| One call, vote plus tester | 14 | $0.90 |
| **Three agents** | **16** | **$0.09** |
| Three agents, vote of five | 15 | $0.27 |
| Three agents, vote plus tester | 15 | $0.80 |

Doing both added nothing, because voting and the agents mostly fix the same questions.

## Score it yourself

Download [BIRD Mini-Dev](https://bird-bench.github.io/), then run `python evaluate.py path/to/MINIDEV`. It picks the same 30 questions and scores four of the six setups. The two tester setups used the authors' [DPC code](https://github.com/HKUSTDial/DPC), which isn't included here.

## Limits

- Thirty questions is a small test. An earlier run with slightly different prompts moved scores by up to three.
- Our scores came from the original notebook. These scripts are a tidied version with the same method and lightly trimmed prompts. The replay and a test on made-up data both pass, but the 30 questions haven't been rerun with them.
- A query that runs can still answer the wrong question. Someone has to check the meaning.

## Credits

By Jesse Quilantan, Ishika Wadagbalkar and Xu Yang.

The method is [MAC-SQL](https://aclanthology.org/2025.coling-main.36/) (Wang et al., COLING 2025). Voting is Self-Consistency (Wang et al., ICLR 2023). The tester is [DPC](https://arxiv.org/abs/2604.15163) (Li et al.). Questions come from the BIRD benchmark (Li et al., NeurIPS 2023).

We used Claude to turn the notebook into scripts, design the deck and draft this page. Code is under the MIT License.
