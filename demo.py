"""Watch the three agents answer one question about a tiny food database.

    python demo.py            asks Claude (needs ANTHROPIC_API_KEY)
    python demo.py --replay   uses saved answers, no key needed; the SQL still runs for real
"""
import sqlite3
import sys

import agents

QUESTION = ("For each food category, calculate the average protein content of its foods. Show only categories "
            "whose average protein exceeds the overall average protein across all foods, and rank them from "
            "highest to lowest average.")

con = sqlite3.connect(":memory:")
con.executescript("""
CREATE TABLE foods (food_id INTEGER PRIMARY KEY, food_name TEXT, calories REAL, protein REAL, carbohydrates REAL, fat REAL);
CREATE TABLE food_categories (food_id INTEGER REFERENCES foods (food_id), category TEXT);
INSERT INTO foods VALUES (1,'Greek yogurt',130,17,9,4),(2,'Lentil soup',180,12,30,3),(3,'Almonds',164,6,6,14),
  (4,'Eggs',155,13,1,11),(5,'Oatmeal',150,5,27,3),(6,'Tofu',144,17,3,9),(7,'Apple',95,0.5,25,0.3),(8,'Chickpeas',269,15,45,4.2);
INSERT INTO food_categories VALUES (1,'Dairy'),(2,'Soup'),(3,'Nuts'),(4,'Protein'),(5,'Grains'),(6,'Protein'),(7,'Fruit'),(8,'Legumes');
""")

GOOD = """SELECT fc.category, AVG(f.protein) AS avg_protein
FROM food_categories fc
JOIN foods f ON fc.food_id = f.food_id
GROUP BY fc.category
HAVING AVG(f.protein) > (SELECT AVG(protein) FROM foods)
ORDER BY avg_protein DESC;"""
BROKEN = GOOD.replace("ORDER BY avg_protein", "ORDER BY f.protein_level")   # this column doesn't exist

if "--replay" in sys.argv:
    saved = iter(["foods: food_id, protein\nfood_categories: food_id, category\n"
                  "Foreign key: food_categories.food_id -> foods.food_id",
                  f"```sql\n{GOOD}\n```", f"```sql\n{GOOD}\n```"])
    agents.ask_llm = lambda *args, **kwargs: next(saved)


def show(sql):
    columns, rows, error = agents.run_sql(con, sql)
    if error:
        print("  Database says:", error)
    else:
        print("  " + " | ".join(columns))
        for row in rows:
            print("  " + " | ".join(str(v) for v in row))


schema = agents.describe_schema(con)
print("QUESTION\n" + QUESTION)
kept = agents.selector(QUESTION, schema)
print("\nSELECTOR keeps\n" + kept)
sql = agents.decomposer(QUESTION, kept)
print("\nDECOMPOSER writes\n" + sql + "\n")
show(sql)

print("\n\nNow the same query, broken on purpose\n")
print(BROKEN)
show(BROKEN)
fixed, _ = agents.repair_until_it_runs(con, QUESTION, kept, BROKEN)
print("\nREFINER repairs it\n" + fixed + "\n")
show(fixed)
