"""Run Lane 2 stages 3-5, and the full weekend list, in order.
Run: uv run python -m rank [--weekend-start YYYY-MM-DD] [--use-fixtures]"""
from rank import enrich, more, rank, shortlist
from rank.common import args, setup_logging

if __name__ == "__main__":
    setup_logging()
    a = args("Lane 2: shortlist, enrich, rank")
    shortlist.main(a.weekend_start, a.use_fixtures)
    enrich.main()
    rank.main()
    more.main()
