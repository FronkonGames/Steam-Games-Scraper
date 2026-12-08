########################################################################################################################
# Copyright (c) Martin Bustos @FronkonGames <fronkongames@gmail.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
# documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
# permit persons to whom the Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all copies or substantial portions of
# the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
# WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
########################################################################################################################
__author__    = "Martin Bustos <fronkongames@gmail.com>"
__copyright__ = "Copyright 2022, Martin Bustos"
__license__   = "MIT"
__version__   = "1.5.0"
__email__     = "fronkongames@gmail.com"

import sys
import os
import re
from ssl import SSLError
import requests
import json
import time
import traceback
import argparse
import random
import datetime as dt
import csv

# Initialize a global session for connection pooling
session = requests.Session()

DEFAULT_INFILE   = 'games.json'
DEFAULT_OUTFILE  = 'games.json'
APPLIST_FILE     = 'applist.json'
DISCARDED_FILE   = 'discarded.json'
NOTRELEASED_FILE = 'notreleased.json'
DEFAULT_SLEEP    = 1.5
DEFAULT_RETRIES  = 4
DEFAULT_AUTOSAVE = 100
DEFAULT_TIMEOUT  = 10
DEFAULT_CURRENCY = 'us'
DEFAULT_LANGUAGE = 'en'
TRANSIENT_REASONS = ('bad_response', 'exception')  # Not saved in discarded, retried next run
MAX_CONSECUTIVE_FAILURES = 10  # Stop the session if Steam keeps failing
AI_BATCH_SIZE    = 100   # Apps per IStoreBrowseService/GetItems request
DEFAULT_REFRESH  = 0     # Games already in the dataset to re-scrape each run (oldest first)
STEAMSPY_FIELDS  = ['user_score', 'score_rank', 'positive', 'negative', 'estimated_owners',
                    'average_playtime_forever', 'average_playtime_2weeks', 'median_playtime_forever',
                    'median_playtime_2weeks', 'discount', 'peak_ccu', 'tags']
LOG_ICON         = ['i', 'W', 'E', '!']
INFO             = 0
WARNING          = 1
ERROR            = 2
EXCEPTION        = 3

def Log(level, message):
  '''
  Format and print a log message.
  '''
  print(f"[{LOG_ICON[level]} {dt.datetime.now().strftime('%H:%M:%S')}] {message}")

def ProgressBar(title, count, total):
  '''
  Displays and updates a progress bar.
  '''
  bar_len = 75
  filled_len = int(round(bar_len * count / float(total)))

  percents = round(100.0 * count / float(total), 2)
  bar = '█' * filled_len + '░' * (bar_len - filled_len)

  sys.stdout.write(f"[i {dt.datetime.now().strftime('%H:%M:%S')}] {title} {bar} {percents}% (CTRL+C to exit). \r")
  sys.stdout.flush()

def SanitizeText(text):
  '''
  Removes HTML codes, escape codes and URLs.
  '''
  text = text.replace('\n\r', ' ')
  text = text.replace('\r\n', ' ')
  text = text.replace('\r \n', ' ')
  text = text.replace('\r', ' ')
  text = text.replace('\n', ' ')
  text = text.replace('\t', ' ')
  text = text.replace('&quot;', "'")
  text = re.sub(r'(https|http)?:\/\/(\w|\.|\/|\?|\=|\&|\%)*\b', '', text, flags=re.MULTILINE)
  text = re.sub('<[^<]+?>', ' ', text)
  text = re.sub(' +', ' ', text)
  text = text.lstrip(' ')

  return text

def PriceToFloat(price, decimals=2):
  '''
  Price in text to float. Use locate?
  '''
  price = price.replace(',', '.')

  return round(float(re.findall('([0-9]+[,.]+[0-9]+)', price)[0]), decimals)

def DoRequest(url, parameters=None, retryTime=5, successCount=0, errorCount=0, retries=0):
  '''
  Makes a Web request. If an error occurs, retry with exponential backoff.

  Returns the response on HTTP 200, or None when the request keeps failing
  (the caller decides what to do; the session is never killed from here).
  HTTP 429 honours Retry-After (minimum 60 seconds). 'retries' == 0 means
  retry forever. successCount/errorCount are kept for compatibility.
  '''
  wait = max(1.0, retryTime)
  attempt = 0
  while True:
    attempt += 1
    response = None
    try:
      response = session.get(url=url, params=parameters, timeout=DEFAULT_TIMEOUT)
    except (requests.exceptions.RequestException, SSLError) as ex:
      problem = f'{type(ex).__name__}'
    else:
      if response.status_code == 200:
        return response
      problem = f'HTTP {response.status_code} {response.reason}'
      if response.status_code in (400, 401, 404):
        Log(WARNING, f'{problem}, not retrying')
        return None
      if response.status_code == 429:
        wait = max(wait, 60)
      retry_after = response.headers.get('Retry-After', '')
      if retry_after.isdigit():
        wait = max(wait, int(retry_after))

    if retries > 0 and attempt > retries:
      Log(ERROR, f'{problem}. No more retries available, skipping.')
      return None

    Log(WARNING, f'{problem}, retrying in {wait:.0f} seconds')
    time.sleep(wait)
    wait = min(wait * 2, 300)

def SteamRequest(appID, retryTime, successRequestCount, errorRequestCount, retries, currency=DEFAULT_CURRENCY, language=DEFAULT_LANGUAGE):
  '''
  Request and parse information about a Steam app.
  '''
  url = "https://store.steampowered.com/api/appdetails/"
  response = DoRequest(url, {"appids": appID, "cc": currency, "l": language}, retryTime, successRequestCount, errorRequestCount, retries)
  if response:
    try:
      data = response.json()
      app = data[appID]
      if app['success'] == False:
        return None, 'no_success', 'Unknown'
      
      app_data = app['data']
      name = app_data.get('name', 'Unknown')
      
      if app_data.get('type') != 'game':
        return None, app_data.get('type', 'not_game'), name
      elif app_data.get('is_free') == False and 'price_overview' in app_data and app_data['price_overview'].get('final_formatted') == '':
        return None, 'no_price', name
      elif 'developers' in app_data and len(app_data['developers']) == 0:
        return None, 'no_developer', name
      else:
        return app_data, 'ok', name
    except Exception as ex:
      Log(EXCEPTION, f'An exception of type {ex} occurred. Traceback: {traceback.format_exc()}')
      return None, 'exception', 'Unknown'
  else:
    Log(ERROR, 'Bad response')
    return None, 'bad_response', 'Unknown'

def SteamSpyRequest(appID, retryTime, successRequestCount, errorRequestCount, retries):
  '''
  Request and parse information about a Steam app using SteamSpy.

  SteamSpy sometimes answers with an empty body, an HTML page (Cloudflare /
  overload / maintenance) or a 429/5xx instead of JSON. Those cases are retried
  with exponential backoff and, if they keep failing, the SteamSpy data is just
  skipped for this app so the scrape keeps going (SteamSpy info is optional).
  '''
  url = "https://steamspy.com/api.php"
  parameters = {"request": "appdetails", "appid": appID}
  attempts = max(1, retries if retries > 0 else DEFAULT_RETRIES)
  wait = max(1.0, retryTime)

  for attempt in range(1, attempts + 1):
    response = None
    try:
      response = session.get(url=url, params=parameters, timeout=DEFAULT_TIMEOUT)
    except (requests.exceptions.RequestException, SSLError) as ex:
      problem = f'{type(ex).__name__}'
    else:
      if response.status_code == 200:
        text = response.text.strip()
        if text:
          try:
            data = response.json()
            if isinstance(data, dict):
              return data if data.get('developer') else None
            problem = f'unexpected JSON type {type(data).__name__}'
          except ValueError:
            snippet = re.sub(r'\s+', ' ', text[:120])
            problem = f'non-JSON body ({response.headers.get("Content-Type", "?")}): "{snippet}"'
        else:
          problem = 'empty body'
      else:
        problem = f'HTTP {response.status_code} {response.reason}'
        if response.status_code == 404:
          return None
        if response.status_code == 429:
          wait = max(wait, 60)
        retry_after = response.headers.get('Retry-After', '')
        if retry_after.isdigit():
          wait = max(wait, int(retry_after))

    if attempt < attempts:
      Log(WARNING, f'SteamSpy {appID}: {problem}. Retry {attempt}/{attempts - 1} in {wait:.1f} seconds')
      time.sleep(wait)
      wait = min(wait * 2, 300)
    else:
      Log(WARNING, f'SteamSpy {appID}: {problem}. Skipping SteamSpy data for this app')

  return None

def ParseSteamGame(app):
  '''
  Parse game info.
  '''
  game = {}
  game['name'] = app['name'].strip()
  game['release_date'] = app['release_date']['date'] if 'release_date' in app and not app['release_date']['coming_soon'] else ''
  game['required_age'] = int(str(app['required_age']).replace('+', '')) if 'required_age' in app else 0

  if app['is_free'] or 'price_overview' not in app:
    game['price'] = 0.0
    game['initial_price'] = 0.0
    game['discount_percent'] = 0
  else:
    price_overview = app['price_overview']
    if 'final' in price_overview:
      game['price'] = round(int(price_overview['final']) * 0.01, 2)
    else:
      game['price'] = PriceToFloat(price_overview['final_formatted'])
    game['initial_price'] = round(int(price_overview['initial']) * 0.01, 2) if 'initial' in price_overview else game['price']
    game['discount_percent'] = int(price_overview.get('discount_percent', 0) or 0)

  game['dlc_count'] = len(app['dlc']) if 'dlc' in app else 0
  game['detailed_description'] = app['detailed_description'].strip() if 'detailed_description' in app else ''
  game['about_the_game'] = app['about_the_game'].strip() if 'about_the_game' in app else ''
  game['short_description'] = app['short_description'].strip() if 'short_description' in app else ''
  game['reviews'] = app['reviews'].strip() if 'reviews' in app else ''
  game['header_image'] = app['header_image'].strip() if 'header_image' in app and app['header_image'] else ''
  game['website'] = app['website'].strip() if 'website' in app and app['website'] is not None else ''
  game['support_url'] = app['support_info']['url'].strip() if 'support_info' in app else ''
  game['support_email'] = app['support_info']['email'].strip() if 'support_info' in app else ''
  game['windows'] = True if app['platforms']['windows'] else False
  game['mac'] = True if app['platforms']['mac'] else False
  game['linux'] = True if app['platforms']['linux'] else False
  game['metacritic_score'] = int(app['metacritic']['score']) if 'metacritic' in app else 0
  game['metacritic_url'] = app['metacritic']['url'] if 'metacritic' in app else ''
  game['achievements'] = int(app['achievements']['total']) if 'achievements' in app else 0
  game['recommendations'] = app['recommendations']['total'] if 'recommendations' in app else 0
  game['notes'] = app['content_descriptors']['notes'] if 'content_descriptors' in app and app['content_descriptors']['notes'] is not None else ''
  # Steam content descriptor ids (e.g. 1 = some nudity or sexual content, 2 = frequent violence or gore,
  # 3 = adult only sexual content, 4 = frequent nudity or sexual content, 5 = general mature content).
  game['content_descriptors'] = []
  if 'content_descriptors' in app and app['content_descriptors'].get('ids'):
    game['content_descriptors'] = [int(x) for x in app['content_descriptors']['ids']]

  game['supported_languages'] = []
  game['full_audio_languages'] = []

  if 'supported_languages' in app:
    languagesApp = app['supported_languages']
    languagesApp = re.sub('<[^<]+?>', '', languagesApp)
    languagesApp = languagesApp.replace('languages with full audio support', '')

    languages = languagesApp.split(', ')
    for lang in languages:
      if '*' in lang:
        game['full_audio_languages'].append(lang.replace('*', ''))
      game['supported_languages'].append(lang.replace('*', ''))

  game['packages'] = []
  if 'package_groups' in app:
    for package in app['package_groups']:
      subs = []
      if 'subs' in package:
        for sub in package['subs']:
          subs.append({'text': SanitizeText(sub['option_text']),
                       'description': sub['option_description'],
                       'price': round(float(sub['price_in_cents_with_discount']) * 0.01, 2) }) 

      game['packages'].append({'title': SanitizeText(package['title']), 'description': SanitizeText(package['description']), 'subs': subs})

  game['developers'] = []
  if 'developers' in app:
    for developer in app['developers']:
      game['developers'].append(developer.strip())

  game['publishers'] = []
  if 'publishers' in app:
    for publisher in app['publishers']:
      game['publishers'].append(publisher.strip())

  game['categories'] = []
  if 'categories' in app:
    for category in app['categories']:
      game['categories'].append(category['description'])

  game['genres'] = []
  if 'genres' in app:
    for genre in app['genres']:
      game['genres'].append(genre['description'])

  game['screenshots'] = []
  if 'screenshots' in app:
    for screenshot in app['screenshots']:
      game['screenshots'].append(screenshot['path_full'])

  game['movies'] = []
  if 'movies' in app:
    for movie in app['movies']:
      # Steam no longer serves direct mp4/webm files, only streams (HLS / DASH).
      if movie.get('hls_h264'):
        game['movies'].append(movie['hls_h264'])
      elif movie.get('dash_h264'):
        game['movies'].append(movie['dash_h264'])
      elif movie.get('dash_av1'):
        game['movies'].append(movie['dash_av1'])
      elif 'mp4' in movie and movie['mp4'].get('max'):
        game['movies'].append(movie['mp4']['max'])

  game['detailed_description'] = SanitizeText(game['detailed_description'])
  game['about_the_game'] = SanitizeText(game['about_the_game'])
  game['short_description'] = SanitizeText(game['short_description'])
  game['reviews'] = SanitizeText(game['reviews'])
  game['notes'] = SanitizeText(game['notes'])

  return game

def SaveJSON(data, filename, backup = False):
  try:
    if backup == True and os.path.exists(filename):
      name, ext = os.path.splitext(filename)
      os.replace(filename, name + '.bak')

    with open(filename, 'w', encoding='utf-8') as fout:
      fout.seek(0)
      fout.write(json.dumps(data, indent=4, ensure_ascii=False))
      fout.truncate()
  except Exception as ex:
    Log(EXCEPTION, f'An exception of type {ex} occurred. Traceback: {traceback.format_exc()}')
    sys.exit()

def LoadJSON(filename):
  '''
  Load a JSON file.
  '''
  data = None
  try:
    if os.path.exists(filename):
      Log(INFO, f"Loading '{filename}'")
      with open(filename, 'r', encoding='utf-8') as fin:
        text = fin.read()
        if len(text) > 0:
          data = json.loads(text)
  except Exception as ex:
    Log(EXCEPTION, f'An exception of type {ex} occurred. Traceback: {traceback.format_exc()}')
    sys.exit()

  return data

def Now():
  '''
  Current UTC time in ISO 8601.
  '''
  return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def AddSteamSpyData(game, appID, args, previous=None):
  '''
  Add SteamSpy info to a game. If SteamSpy fails, keep the previous values (when refreshing) or use defaults.
  '''
  extra = SteamSpyRequest(appID, min(4, args.sleep), 0, 0, args.retries) if args.steamspy else None
  if extra != None:
    game['user_score'] = extra['userscore']
    game['score_rank'] = extra['score_rank']
    game['positive'] = extra['positive']
    game['negative'] = extra['negative']
    game['estimated_owners'] = extra['owners'].replace(',', '').replace('..', '-')
    game['average_playtime_forever'] = extra['average_forever']
    game['average_playtime_2weeks'] = extra['average_2weeks']
    game['median_playtime_forever'] = extra['median_forever']
    game['median_playtime_2weeks'] = extra['median_2weeks']
    game['discount'] = extra['discount']
    game['peak_ccu'] = extra['ccu']
    game['tags'] = extra['tags']
  elif previous is not None and all(key in previous for key in STEAMSPY_FIELDS):
    for key in STEAMSPY_FIELDS:
      game[key] = previous[key]
  else:
    game['user_score'] = 0
    game['score_rank'] = ""
    game['positive'] = 0
    game['negative'] = 0
    game['estimated_owners'] = "0 - 0"
    game['average_playtime_forever'] = 0
    game['average_playtime_2weeks'] = 0
    game['median_playtime_forever'] = 0
    game['median_playtime_2weeks'] = 0
    game['discount'] = 0
    game['peak_ccu'] = 0
    game['tags'] = []

def Refresh(dataset, args):
  '''
  Re-scrape the args.refresh games of the dataset that were checked longest ago, to keep prices, reviews,
  owners, etc. up to date. Games without 'last_checked' (scraped by older versions) go first.
  '''
  if args.refresh <= 0 or len(dataset) == 0:
    return 0

  ordered = sorted(dataset.keys(), key=lambda appID: dataset[appID].get('last_checked', dataset[appID].get('last_updated', '')))
  appIDs = ordered[:args.refresh]
  Log(INFO, f'Refreshing {len(appIDs)} games')

  refreshed = 0
  consecutiveFailures = 0
  total = len(appIDs)
  try:
    for count, appID in enumerate(appIDs, 1):
      previous = dataset[appID]
      app, reason, name = SteamRequest(appID, min(4, args.sleep), 0, 0, args.retries, args.currency, args.language)
      if reason in TRANSIENT_REASONS:
        consecutiveFailures += 1
        if consecutiveFailures >= MAX_CONSECUTIVE_FAILURES:
          Log(ERROR, f'{consecutiveFailures} consecutive failures, Steam seems unavailable. Stopping refresh.')
          break
      else:
        consecutiveFailures = 0
        game = None
        if app:
          try:
            game = ParseSteamGame(app)
          except Exception as ex:
            Log(EXCEPTION, f'{appID}: error parsing ({type(ex).__name__}: {ex}), keeping old data')

        if game is not None and game['release_date'] != '':
          AddSteamSpyData(game, appID, args, previous)
          game['last_updated'] = Now()
          game['last_checked'] = game['last_updated']
          dataset[appID] = game
          refreshed += 1
        else:
          # Delisted, region locked, etc.: keep the old data, but move it to the back of the queue.
          previous['last_checked'] = Now()

        if args.autosave > 0 and refreshed > 0 and refreshed % args.autosave == 0:
          SaveJSON(dataset, args.outfile, True)

      time.sleep(args.sleep if random.random() > 0.1 else args.sleep * 2.0)
      ProgressBar('Refreshing', count, total)
  except KeyboardInterrupt:
    pass

  print('\r')
  Log(INFO, f'{refreshed} games refreshed')
  return refreshed

def UpdateAIDisclosure(dataset, args):
  '''
  Update 'uses_ai' and 'ai_disclosure' (Steam's "AI Generated Content Disclosure") for every game of the
  dataset. appdetails does not include it, so it is requested in batches with IStoreBrowseService/GetItems
  (extra_details.content_survey_ai_notes). Games Steam does not return keep their previous values.
  '''
  appIDs = list(dataset.keys())
  if len(appIDs) == 0:
    return 0

  Log(INFO, f'Updating AI disclosure of {len(appIDs)} games')
  url = 'https://api.steampowered.com/IStoreBrowseService/GetItems/v1/'
  updated = 0
  withAI = 0
  consecutiveFailures = 0
  total = len(appIDs)
  try:
    for start in range(0, total, AI_BATCH_SIZE):
      batch = appIDs[start:start + AI_BATCH_SIZE]
      request = {
        'ids': [{'appid': int(appID)} for appID in batch],
        'context': {'language': 'english', 'country_code': args.currency.upper()},
        'data_request': {'include_extra_details': True}
      }
      response = DoRequest(url, {'input_json': json.dumps(request)}, min(4, args.sleep), 0, 0, args.retries)
      items = None
      if response:
        try:
          items = response.json().get('response', {}).get('store_items')
        except ValueError:
          items = None

      if items is None:
        consecutiveFailures += 1
        Log(WARNING, 'AI disclosure: bad response, skipping batch')
        if consecutiveFailures >= MAX_CONSECUTIVE_FAILURES:
          Log(ERROR, f'{consecutiveFailures} consecutive failures. Stopping AI disclosure update.')
          break
      else:
        consecutiveFailures = 0
        for item in items:
          appID = str(item.get('appid', item.get('id', '')))
          if appID not in dataset or item.get('success', 0) != 1:
            continue
          notes = (item.get('extra_details') or {}).get('content_survey_ai_notes') or ''
          notes = SanitizeText(notes).strip()
          dataset[appID]['uses_ai'] = notes != ''
          dataset[appID]['ai_disclosure'] = notes
          updated += 1
          withAI += 1 if notes != '' else 0

      time.sleep(args.sleep)
      ProgressBar('AI disclosure', min(start + AI_BATCH_SIZE, total), total)
  except KeyboardInterrupt:
    pass

  print('\r')
  Log(INFO, f'AI disclosure updated for {updated} games, {withAI} of them disclose AI generated content')
  if updated > 1000 and withAI == 0:
    Log(WARNING, 'No game discloses AI: the Steam API may have changed, check UpdateAIDisclosure()')
  return updated

def Scraper(dataset, notreleased, discarded, args, steam_api_key, appIDs = None):
  '''
  Search games in Steam.
  '''
  apps = []
  if appIDs is None:
    # Load existing applist if it exists
    if os.path.exists(APPLIST_FILE):
      with open(APPLIST_FILE, 'r', encoding='utf-8') as fin:
        text = fin.read()
        if len(text) > 0:
          apps = json.loads(text)
          Log(INFO, f'List with {len(apps)} games loaded from {APPLIST_FILE}')

    # Update from Steam if not explicitly disabled
    if args.only_applist == False:
      Log(INFO, 'Updating list of games from Steam')
      steam_apps = []
      last_appid = 0
      while True:
        parameters = {
          'key': steam_api_key,
          'max_results': 50000,
          'last_appid': last_appid
        }
        response = DoRequest('https://api.steampowered.com/IStoreService/GetAppList/v1/', parameters)
        if response:
          data = response.json()
          if 'response' in data and 'apps' in data['response']:
            batch = [str(x["appid"]) for x in data['response']['apps']]
            steam_apps.extend(batch)
            if data['response'].get('have_more_results'):
              last_appid = data['response'].get('last_appid')
              Log(INFO, f'Retrieved {len(steam_apps)} apps from Steam...')
              time.sleep(args.sleep)
            else:
              break
          else:
            Log(ERROR, 'Unexpected response format from Steam API')
            break
        else:
          break

      if steam_apps:
        # Merge and remove duplicates
        apps = list(set(apps + steam_apps))
        Log(INFO, f'List updated: {len(apps)} total games')
        with open(APPLIST_FILE, 'w', encoding='utf-8') as fout:
          fout.seek(0)
          fout.write(json.dumps(apps, indent=4, ensure_ascii=False))
          fout.truncate()
    elif not apps:
      Log(ERROR, f'{APPLIST_FILE} not found and --only-applist is enabled')
      sys.exit()
  else:
    apps = appIDs

  if apps:
    gamesAdded = 0
    gamesNotReleased = 0
    gamesDiscarded = 0
    successRequestCount = 0
    errorRequestCount = 0
    consecutiveFailures = 0

    random.shuffle(apps)
    total = len(apps)
    count = 0

    try:
      for appID in apps:
        if appID not in dataset and appID not in discarded:
          if args.released and appID in notreleased:
            continue

          app, reason, name = SteamRequest(appID, min(4, args.sleep), successRequestCount, errorRequestCount, args.retries, args.currency, args.language)
          if reason not in TRANSIENT_REASONS:
            consecutiveFailures = 0
          if app:
            game = ParseSteamGame(app)
            if game['release_date'] != '':
              AddSteamSpyData(game, appID, args)
              game['last_updated'] = Now()
              game['last_checked'] = game['last_updated']

              dataset[appID] = game
              gamesAdded += 1

              if appID in notreleased:
                notreleased.remove(appID)

              if args.autosave > 0 and gamesAdded > 0 and gamesAdded % args.autosave == 0:
                SaveJSON(dataset, args.outfile, True)
            else:
              if appID not in notreleased:
                notreleased.append(appID)
                gamesNotReleased += 1

                if args.autosave > 0 and gamesNotReleased > 0 and gamesNotReleased % args.autosave == 0:
                  SaveJSON(notreleased, NOTRELEASED_FILE, True)

              text = f"'{game['name']}' is not released yet"
          elif reason in TRANSIENT_REASONS:
            consecutiveFailures += 1
            Log(WARNING, f'{appID}: {reason}, will retry in the next run')
            if consecutiveFailures >= MAX_CONSECUTIVE_FAILURES:
              Log(ERROR, f'{consecutiveFailures} consecutive failures, Steam seems unavailable. Saving and stopping.')
              break
          else:
            discarded[appID] = {'name': name, 'reason': reason}
            gamesDiscarded += 1

          if args.autosave > 0 and gamesDiscarded > 0 and gamesDiscarded % args.autosave == 0:
            SaveJSON(discarded, DISCARDED_FILE, True)

          time.sleep(args.sleep if random.random() > 0.1 else args.sleep * 2.0)
        count += 1
        ProgressBar('Scraping', count, total)
    except KeyboardInterrupt:
      args.interrupted = True

    ProgressBar('Scraping', total, total)
    print('\r')
    SaveJSON(dataset, args.outfile)
    SaveJSON(discarded, DISCARDED_FILE)
    SaveJSON(notreleased, NOTRELEASED_FILE)

    return gamesAdded, gamesNotReleased, gamesDiscarded

  return 0, 0, 0

def UpdateFromCSV(dataset, notreleased, discarded, args, steam_api_key):
  '''
  Update using APPIDs from a CSV file. The first column must contain the APPID.
  '''
  fieldSizeLimit = sys.maxsize
  while True:
    try:
      csv.field_size_limit(fieldSizeLimit)
      break
    except OverflowError:
      fieldSizeLimit = int(fieldSizeLimit / 2)

  if os.path.exists(args.update):
    Log(INFO, f"Loading '{args.update}'")
    appIDs = []
    with open(args.update, encoding='utf8') as csvFile:
      reader = csv.reader(csvFile, delimiter=',', quotechar='|')
      for row in reader:
        if len(row) > 0 and row[0].isnumeric():
          appID = row[0]
          if appID not in dataset and appID not in discarded and appID not in notreleased:
            appIDs.append(appID)

    if len(appIDs) > 0:
      Log(INFO, f"New {len(appIDs)} appIDs loaded from '{args.update}'")

      return Scraper(dataset, notreleased, discarded, args, steam_api_key, appIDs)
    else:
      Log(WARNING, f'No appID loaded from {args.update}')
  else:
    Log(ERROR, f'File {args.update} not found')

  return 0, 0, 0

def str2bool(v):
  if isinstance(v, bool):
    return v
  if v.lower() in ('yes', 'true', 't', '1'):
    return True
  elif v.lower() in ('no', 'false', 'f', '0'):
    return False
  else:
    raise argparse.ArgumentTypeError('Boolean value expected.')

if __name__ == "__main__":
  Log(INFO, f'Steam Games Scraper {__version__} by {__author__}')
  parser = argparse.ArgumentParser(description='Steam games scraper.')
  parser.add_argument('-i', '--infile',   type=str,   default=DEFAULT_INFILE,  help='Input file name')
  parser.add_argument('-o', '--outfile',  type=str,   default=DEFAULT_OUTFILE,  help='Output file name')
  parser.add_argument('-s', '--sleep',    type=float, default=DEFAULT_SLEEP,    help='Waiting time between requests')
  parser.add_argument('-r', '--retries',  type=int,   default=DEFAULT_RETRIES,  help='Number of retries (0 to always retry)')
  parser.add_argument('-a', '--autosave', type=int,   default=DEFAULT_AUTOSAVE, help='Record the data every number of new entries (0 to deactivate)')
  parser.add_argument('-d', '--released', type=str2bool, default=True,             help='If it is on the list of not yet released, no information is requested')
  parser.add_argument('-c', '--currency', type=str,   default=DEFAULT_CURRENCY, help='Currency code')
  parser.add_argument('-l', '--language', type=str,   default=DEFAULT_LANGUAGE, help='Language code')
  parser.add_argument('-p', '--steamspy', type=str2bool, default=True,             help='Add SteamSpy info')
  parser.add_argument('-u', '--update',   type=str,   default='',               help='Update using APPIDs from a CSV file')
  parser.add_argument('-oa', '--only-applist', action='store_true',             help='Only use the applist file, do not update it from Steam')
  parser.add_argument('-ai', '--ai',      type=str2bool, default=True,             help='Update the AI generated content disclosure of all games')
  parser.add_argument('-R', '--refresh',  type=int,   default=DEFAULT_REFRESH,  help='Re-scrape the N games of the dataset checked longest ago (0 to deactivate)')
  args = parser.parse_args()
  random.seed(time.time())

  # Get the Steam API key from the .env file
  STEAM_API_KEY = None
  if os.path.exists('.env'):
    with open('.env', 'r') as f:
      for line in f:
        if line.startswith('STEAM_API_KEY='):
          STEAM_API_KEY = line.split('=', 1)[1].strip()
          break
  else:
    Log(ERROR, 'STEAM_API_KEY not found in .env')
    sys.exit(1)

  if STEAM_API_KEY is None:
    Log(ERROR, 'STEAM_API_KEY not found in .env')
    Log(INFO, 'Create a .env file with the API key. You can get it from https://steamcommunity.com/dev/apikey')
    sys.exit(1)

  dataset = LoadJSON(args.infile)
  discarded = LoadJSON(DISCARDED_FILE)
  notreleased = LoadJSON(NOTRELEASED_FILE)

  if dataset is None:
    dataset = {}

  if discarded is None:
    discarded = {}
  elif isinstance(discarded, list):
    Log(INFO, f'Migrating {len(discarded)} discarded apps to new format')
    discarded = {appID: {'name': 'Unknown', 'reason': 'legacy'} for appID in discarded}

  transient = [appID for appID, info in discarded.items() if isinstance(info, dict) and info.get('reason') in TRANSIENT_REASONS]
  if transient:
    Log(INFO, f'{len(transient)} apps discarded by temporary errors will be retried')
    for appID in transient:
      del discarded[appID]

  if notreleased is None:
    notreleased = []

  Log(INFO, f'Dataset loaded with {len(dataset)} games' if len(dataset) > 0 else 'New dataset created')

  if len(notreleased) > 0:
    Log(INFO, f'{len(notreleased)} games not released yet')

  if len(discarded) > 0:
    Log(INFO, f'{len(discarded)} apps discarded')

  start_time = time.time()
  try:
    added, not_released, discarded_count = (0, 0, 0)
    if args.update == '':
      added, not_released, discarded_count = Scraper(dataset, notreleased, discarded, args, STEAM_API_KEY)
    else:
      added, not_released, discarded_count = UpdateFromCSV(dataset, notreleased, discarded, args, STEAM_API_KEY)
  except (KeyboardInterrupt, SystemExit):
    added, not_released, discarded_count = (0, 0, 0) # Fallback if error occurs before Scraper starts
    args.interrupted = True

  refreshed = 0
  if args.refresh > 0 and not getattr(args, 'interrupted', False):
    try:
      refreshed = Refresh(dataset, args)
    except (KeyboardInterrupt, SystemExit):
      args.interrupted = True

  if args.ai and not getattr(args, 'interrupted', False):
    try:
      UpdateAIDisclosure(dataset, args)
    except (KeyboardInterrupt, SystemExit):
      pass

  end_time = time.time()
  duration = end_time - start_time
  
  if added > 0 or not_released > 0 or discarded_count > 0 or refreshed > 0:
    growth = (added / (len(dataset) - added) * 100) if (len(dataset) - added) > 0 else 100

    print('\n' + '='*50)
    print(f" SESSION STATISTICS")
    print('='*50)
    print(f" Time elapsed:    {time.strftime('%H:%M:%S', time.gmtime(duration))}")
    if added > 0:
      print(f" Avg time/game:   {duration/added:.2f}s")
    print(f" New games:       {added} (+{growth:.2f}% growth)")
    print(f" Not released:    {not_released}")
    print(f" Discarded:       {discarded_count}")
    print(f" Refreshed:       {refreshed}")
    print('-'*50)
    print(f" TOTAL DATABASE STATS")
    print('-'*50)
    print(f" Total games:     {len(dataset)}")
    print(f" Total discarded: {len(discarded)}")
    print(f" Total pending:   {len(notreleased)}")
    print('='*50 + '\n')

  SaveJSON(dataset, args.outfile, args.autosave > 0)
  SaveJSON(discarded, DISCARDED_FILE, args.autosave > 0)
  SaveJSON(notreleased, NOTRELEASED_FILE, args.autosave > 0)

  Log(INFO, 'Done')
