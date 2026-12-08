<p align="center"><img src="images/banner.png"/></p>
<br>

Extract information from all games published in Steam thanks to its [Web API](https://partner.steamgames.com/doc/webapi_overview), and store it in JSON format. It also collects extra data from [SteamSpy](https://steamspy.com/).

I used this code to generate these dataset: '[Steam Games Dataset](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset)'.

# Requisites 🔧

- Python 3.10+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

**Using uv:**

```
uv run SteamGamesScraper.py
```

**Using pip:**

```
pip3 install requests argparse
```

# Steam API Key 🔑

The original public endpoint for retrieving the app list has been deprecated by Steam. The new official method via the `IStoreService` requires a valid Steam API Key.

1. Get your API Key from the [Steam Community Dev page](https://steamcommunity.com/dev/apikey).
2. Create a file named `.env` in the root directory of this project.
3. Add your key to the file like this:
   ```
   STEAM_API_KEY=YOUR_KEY_HERE
   ```

# Usage 🚀

Start generating data simply with:

**Using uv:**

```
uv run SteamGamesScraper.py
```

**Using pip:**

```
python SteamGamesScraper.py
```

The first time, the file `applist.json` will be created with all the IDs provided by Steam (>140K). This requires the `STEAM_API_KEY` to be set in your `.env` file. In subsequent executions, the script will load the existing `applist.json` and update it with any new IDs found on Steam.

If you want to skip the update and only use the local `applist.json` file, use the `-oa` / `--only-applist` parameter.

Only the data of the games are saved. DLCs, demos, music, videos, etc. are ignored and added to the file `discarded.json` (with the reason) so as not to ask for them in future searches. Temporary errors (bad responses, timeouts, parsing errors) are **not** discarded: those games are requested again in the next execution. You can delete the file to ask again for all those IDs.

Finally, in the file '_games.json_' all games are stored, if:

* It have been already been released.
* 'developers' field not empty.
* Price included if its not free.

Each execution does three things:

1. Looks for **new games** (IDs in `applist.json` that are not in `games.json`, `discarded.json` or `notreleased.json`).
2. **Refreshes** the N games of the dataset checked longest ago, if `-R` is used (see [Parameters](#️-parameters)).
3. Updates the **AI generated content disclosure** of all games (in batches of 100, it takes a few minutes).

The format is this:

```
{
    "906850": {
        "name": "...",
        "release_date": "Oct 21, 2008",
        "required_age": 0,
        "price": 0.99,
        "initial_price": 1.99,
        "discount_percent": 50,
        "dlc_count": 0,
        "detailed_description": "...",
        "about_the_game": "...",
        "short_description": "...",
        "reviews": "...",
        "header_image": "...",
        "website": "...",
        "support_url": "...",
        "support_email": "...",
        "windows": true,
        "mac": false,
        "linux": false,
        "metacritic_score": 0,
        "metacritic_url": "...",
        "achievements": 0,
        "recommendations": 0,
        "notes": "",
        "content_descriptors": [
            2,
            5
        ],
        "supported_languages": [
            "English",
            ...
        ],
        "full_audio_languages": [
            "English",
            ...
        ],
        "packages": [
            {
                "title": "...",
                "description": "...",
                "subs": [
                    {
                        "text": "...",
                        "description": "...",
                        "price": 0.99
                    }
                ]
            }
        ],
        "developers": [
            "..."
        ],
        "publishers": [
            "..."
        ],
        "categories": [
            "..."
        ],
        "genres": [
            "..."
        ],
        "screenshots": [
            "..."
        ],
        "movies": [
            "https://.../hls_264_master.m3u8"
        ],
        "user_score": 0,
        "score_rank": "",
        "negative": 0,
        "positive": 1,
        "estimated_owners": "0 - 20000",
        "average_playtime_forever": 0,
        "average_playtime_2weeks": 0,
        "median_playtime_forever": 0,
        "median_playtime_2weeks": 0,
        "discount": "0",
        "peak_ccu": 0,
        "tags": {
            "...": 22,
            ...
        },
        "last_updated": "2026-12-05T00:00:00Z",
        "last_checked": "2026-12-05T00:00:00Z",
        "uses_ai": true,
        "ai_disclosure": "..."
    },
    ...
}
```

Some notes about the fields:

* '_price_' is the current price (with discount, if any), '_initial_price_' the price without discount and '_discount_percent_' the active discount when the game was scraped.
* '_content_descriptors_' are Steam's content descriptor ids: 1 = some nudity or sexual content, 2 = frequent violence or gore, 3 = adult only sexual content, 4 = frequent nudity or sexual content, 5 = general mature content.
* '_movies_' are HLS stream URLs (.m3u8): Steam no longer serves mp4 files. Older entries may still have mp4 URLs.
* '_uses_ai_' and '_ai_disclosure_' come from Steam's "AI Generated Content Disclosure", which is written by the developers themselves (it is not verified by Steam). Since January 2026 it only covers AI content that players see, not tools used during development. Games without this field have not been checked yet.
* '_last_updated_' is when the game data was scraped for the last time, and '_last_checked_' when it was last requested (it may be newer if the game is no longer in the store).
* Fields added in newer versions are missing in games scraped by older versions until they are refreshed.

In the file '_ParseExample.py_' you can see a simple example of how to parse the information.

# 📄 CSV

To convert '_games.json_' to '_games.csv_' use:

```
uv run ConvertToCSV.py -f games.json
```

The columns are: AppID, Name, Release date, Estimated owners, Peak CCU, Required age, Price, Discount, DLC count, About the game, Supported languages, Full audio languages, Reviews, Header image, Website, Support url, Support email, Windows, Mac, Linux, Metacritic score, Metacritic url, User score, Positive, Negative, Score rank, Achievements, Recommendations, Notes, Average playtime forever, Average playtime two weeks, Median playtime forever, Median playtime two weeks, Developers, Publishers, Categories, Genres, Tags, Screenshots, Movies, Initial price, Discount percent, Content descriptors, Last updated, Uses AI and AI disclosure.

New columns are always added at the end, so the position of the old ones does not change. They are empty for games that do not have that data yet.

# ⚙️ Parameters

To change the input file uses the parameter '_-i_' / '_--infile_':

```
uv run SteamGamesScraper.py -i games.json
```

To change the output file uses the parameter '_-o_' / '_--outfile_':

```
uv run SteamGamesScraper.py -o output.json
```

There is a general API rate limit for each unique IP adress of 200 requests in five minutes which is one request every 1.5 seconds. That's why 1.5 seconds are waited by default. You can change this with the parameter '_-s_' / '_--sleep_':

```
uv run SteamGamesScraper.py -s 2.0
```

> **It is not recommended to set the wait time below 1.5 seconds.**

When a request fails it is retried with exponential backoff (up to 5 minutes between retries). If Steam answers _429 Too Many Requests_, it waits at least 60 seconds (or what Steam asks in _Retry-After_). By default it retries up to four times; after that the game is skipped (and requested again in the next execution), the session is not stopped. You can change the number of retries with '_-r_' / '_--retries_':

```
uv run SteamGamesScraper.py -r 10
```

> **Although it is not recommended, you can set always retry by changing the value to 0.**

If 10 games in a row fail, Steam is probably down: the data is saved and the session stops.

You can disable the extra data collected in SteamSpy using '_-p_' / '_--steamspy_':

```
uv run SteamGamesScraper.py -p false
```

> **When this option is deactivated, some data will appear as empty.**

By default prices are requested in US dollars. You can change the currency with the parameter '_-c_' / '_--currency_' and the country or region code:

```
uv run SteamGamesScraper.py -c es
```

By default the language is set to English. You can change the language wit the parameter '_-l_' / '_--language_' and the country or region code:

```
uv run SteamGamesScraper.py -l en
```

The games that have not yet been released are added to the file '_notreleased.json_' and will not be checked again. If you want to ignore this list, you can set the parameter '_-d_' / '_--released_' to _false_, or eliminate the file:

```
uv run SteamGamesScraper.py -d false
```

Games already in the dataset are not requested again, so their prices, reviews, owners, etc. get old. With '_-R_' / '_--refresh_' the N games checked longest ago (games scraped by older versions first) are scraped again after looking for new games. If SteamSpy fails, its previous values are kept; if the game is no longer in the store, its data is kept as is and it goes to the end of the queue. At about 3 seconds per game, 10.000 games take around 8 hours:

```
uv run SteamGamesScraper.py -R 10000
```

The AI generated content disclosure of all games is updated in each execution. It uses few requests (100 games per request), but you can disable it with '_-ai_' / '_--ai_':

```
uv run SteamGamesScraper.py -ai false
```

At the end of the scan, or by pressing _Ctrl + C_, all data are recorded. You can activate the _auto-save_ to activate each X new entries with '_-a_' / '_--autosave_':

```
uv run SteamGamesScraper.py -a 100
```

> A backup file will also be generated with the previous data.

Do you want to add new games from a file? You can use the parameter '_-u_' / '_--update_' and the CSV file name to add new games. The AppID must be in the first column.

```
uv run SteamGamesScraper.py -u update.csv
```

To only use the local `applist.json` file and skip checking for new games from Steam, use the parameter `-oa` / `--only-applist`:

```
uv run SteamGamesScraper.py -oa
```


## Contributors ✨

[![](https://github.com/DanielSchimit.png?size=75)](https://github.com/DanielSchimit)
[![](https://github.com/xArkqngel.png?size=75)](https://github.com/xArkqngel)

## License 📜

Code released under [MIT License](https://github.com/FronkonGames/Machine-Learning-Game-Ideas/blob/main/LICENSE.md).
