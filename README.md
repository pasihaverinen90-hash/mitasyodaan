# mitasyodaan
app/site to help plan meals for week and to provide recipes

Perheen oma apu arkiruokien suunnitteluun. Projektissa on kaksi osaa:

- **Kerääjä** (`collector/`) kerää reseptejä suomalaisilta reseptisivustoilta
  SQLite-tietokantaan `data/recipes.db`.
- **Käyttöliittymä** (`webapp/`) on selainsovellus. Sillä arvotaan seuraavat ruoat
  sekä selataan, haetaan ja karsitaan reseptejä.
- **Pages-versio** (`site/`) on samat toiminnot GitHub Pagesissa: reseptit salattuina,
  ja sivu kysyy salasanan.

## Asennus

Vaatii Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Testit: `python -m unittest discover -s tests -t .` ja selainversion logiikka
`node --test tests/js/*.test.mjs` (vaatii Node.js:n).

## Käyttöliittymä (`webapp/`)

```bash
python -m webapp                          # http://127.0.0.1:5000
python -m webapp --port 8000 --db muu.db  # toinen portti tai tietokanta
```

Codespacesissa sivun saa auki VS Coden Ports-välilehdeltä (portti 5000).

- **Ruokalista** (etusivu): seuraavien ruokien arvonta, ks. alla.
- **Reseptit** (`/reseptit`): haku, suodattimet ja reseptikortit.
  - Haku etsii sanoja reseptin nimestä ja aineksista. Jos sanoja on useampi,
    jokaisen pitää löytyä.
  - Haku löytää myös sanan osia: "kana" löytää kanafileen ja kanakeiton. Tunnetut
    harhaosumat, kuten porkkana ja kananmuna, on suljettu pois (`_FALSE_FRIENDS`
    tiedostossa `collector/db.py`).
  - Suodattimet: ruokalaji (myös "Ei tiedossa"), enimmäisaika, lähde ja ruokavalio.
- **Reseptisivu**: ainekset ruksattavina riveinä ryhmäotsikoineen, valmistusohje,
  ruokavaliot ja linkki alkuperäiseen reseptiin. Kuva ladataan suoraan
  lähdesivustolta. **Lisää ruokalistalle** lisää reseptin ruokalistalle lukittuna.
- **Ei jatkossa** piilottaa reseptin listalta.
  - Ilmoituksessa on Kumoa-painike.
  - Piilotetut löytyvät sivulta "Ei jatkossa", josta ne voi palauttaa.
- **Poista pysyvästi** poistaa reseptin tietokannasta. Reseptin osoite jää URL-jonoon
  tilaan `rejected`, joten kerääjä ei hae sitä uudelleen, ei myöskään
  `--refresh`-ajossa.

Sovellus on tarkoitettu vain omaan käyttöön, eikä siinä ole kirjautumista.

- Oletuksena se kuuntelee vain osoitetta 127.0.0.1.
- `--host 0.0.0.0` avaa sen koko verkkoon. Käytä sitä vain luotetussa kotiverkossa,
  äläkä yhdessä `--debug`-valinnan kanssa.
- Codespacesissa pidä portin näkyvyys yksityisenä (Private). Se on oletus.

Ympäristömuuttujat:

- `RESEPTI_DB`: tietokanta, jos `--db`-valintaa ei anneta.
- `SECRET_KEY`: istuntoavain. Jos sitä ei anneta, avain arvotaan joka käynnistyksellä.

### Ruokalista ja arvonta

**Ruoka loppui – suunnittele seuraavat** arpoo kolme ruokaa. Ruokalista on tallessa
tietokannassa, joten kaikki näkevät saman listan.

- **Lukitse** pitää ruoan listalla. **Arvo lukitsemattomat uudelleen** vaihtaa muut.
- **Vaihda** arpoo yhden ruoan uudelleen. Valikosta voi rajata, mitä paikalle
  arvotaan: mikä vain, kana, jauheliha, liha, kala, kasvisruoka tai keitto.
- **+ Lisää ruoka** ja **Poista listalta** muuttavat ruokien määrää (enintään 7).
- **Ei jatkossa** merkitsee ruoan "ei jatkossa" ja arpoo tilalle uuden.
- Uusi **Ruoka loppui** -painallus korvaa listan. Vanhat listat jäävät tietokantaan.

Arvonnan säännöt ovat tiedostossa `webapp/planner.py`:

- Mukana ovat vain aktiiviset reseptit.
- Ruoaksi kelpaavat pääruoat ja keitot. Salaatit ja reseptit, joiden ruokalaji ei ole
  tiedossa, kelpaavat, jos niistä löytyy pääraaka-aine tai ne ovat keittoja.
- Pääraaka-aine päätellään reseptin nimestä ja ainesten nimistä (`_TAGS`):
  - Liemet ja kastikkeet, kuten kanaliemi ja kalakastike, eivät ratkaise.
  - Kasvisruoka tarkoittaa, ettei aineksista löydy lihaa tai kalaa tai että lähde
    merkitsee reseptin kasvisruoaksi.
  - Päättely on arvio, eikä sitä tallenneta tietokantaan.
- Arvonta noudattaa näitä ehtoja tärkeysjärjestyksessä. Ehtoja kevennetään vain, jos
  sopivia reseptejä ei muuten ole.
  1. Arvottu ruoka vaihtuu: sama ruoka ei tule takaisin.
  2. Kahden edellisen listan ruokia ei toisteta.
  3. Listalle tulee eri pääraaka-aineita.

## Pages-versio (`site/`)

Selainversio julkaistaan GitHub Pagesiin: https://pasihaverinen90-hash.github.io/mitasyodaan/

GitHub Pages näyttää vain staattisia tiedostoja, ja sivu on julkinen. Siksi:

- Reseptikirjasto on salattuna tiedostossa `site/data.bin`. Salaus on AES-256-GCM, ja avain
  johdetaan salasanasta PBKDF2-HMAC-SHA256:lla (600 000 kierrosta). Sivu kysyy salasanan
  kerran kullakin laitteella. Ilman salasanaa sivulla näkyy vain salasanalomake.
- Salasana on tiedostossa `.pages-salasana`, joka ei mene gittiin. Salattu tiedosto on
  kenen tahansa ladattavissa, joten salasanan on oltava pitkä (vähintään 12 merkkiä).
- Ruokalista ja "Ei jatkossa" -merkinnät tallentuvat selaimeen (localStorage). Ne eivät
  siirry Codespacesin tietokantaan eivätkä toiselle laitteelle itsestään. **Jaa lista**
  tekee linkin, jolla ruokalistan saa toiselle laitteelle.
- Pages-versiossa reseptejä ei voi poistaa pysyvästi.

Reseptien päivitys Pagesiin:

```bash
python -m webapp.pages          # vie ja salaa data/recipes.db -> site/data.bin
git add site && git commit -m "Päivitä reseptit" && git push
```

GitHub Actions (`.github/workflows/pages.yml`) julkaisee `site/`-kansion, kun se muuttuu.

Salasanan vaihto (salasana ei näy näytöllä):

```bash
read -rs -p "Uusi salasana: " P && printf '%s\n' "$P" > .pages-salasana && unset P
python -m webapp.pages
```

Kun salasana vaihtuu, laitteet kysyvät uuden salasanan. `--new-salt` vaihtaa avaimen
ilman salasanan vaihtoa, jolloin laitteet kysyvät salasanan uudelleen.

Tiedostot:

- `app.js`: näkymät
- `planner.js`: arvonta, samat säännöt kuin `webapp/planner.py`:ssä
- `library.js`: haku
- `vault.js`: salauksen purku
- `style.css`: kopio tiedostosta `webapp/static/style.css`, ja rakennuskomento päivittää sen

## Reseptien kerääjä (`collector/`)

Kerää reseptejä henkilökohtaiseen reseptikirjastoon. Kirjastosta voi hakea reseptejä
raaka-aineen, ruokalajin, valmistusajan ja ruokavalion perusteella.

### Käyttö

```bash
# Testikeräys: 5 reseptiä kustakin lähteestä
python -m collector collect --test

# Vain tietyt lähteet, 50 reseptiä kustakin
python -m collector collect --sources valio,arla --limit 50

# Kaikki reseptit kaikista lähteistä (kestää kauan: 3 s jokaisen pyynnön välissä)
python -m collector collect

# Keskeytyneen keräyksen jatkaminen: aja sama komento uudelleen
python -m collector collect --limit 50
python -m collector collect --retry-failed      # yritä myös epäonnistuneita (enintään 3 kertaa)
python -m collector collect --refresh           # päivitä jo kerätyt reseptit

# Tilanne lähteittäin (reseptimäärät, jono, estot)
python -m collector stats
python -m collector sources

# Haku
python -m collector search -i kana -i riisi           # sisältää kanaa JA riisiä
python -m collector search -k Pääruoat -t 30          # yhtenäistetty ruokalaji, enintään 30 min
python -m collector search -d pääruoka                # lähteen oma ruokalajimerkintä
python -m collector search --diet gluteeniton --diet maidoton -c keitot
python -m collector search -q lasagne
python -m collector search --hidden                   # "Ei jatkossa" -merkityt
python -m collector show 12                           # yksi resepti; --json koneluettavana

# Siistiminen tietokannassa (ei verkkohakuja)
python -m collector brands            # rivit, joissa saattaa yhä olla tuotemerkki
python -m collector brands --changed  # lisäksi kaikki muutetut rivit: alkuperäinen -> yleisnimi
python -m collector normalize         # aja tuotemerkki-, ryhmäotsikko- ja ruokalajisäännöt uudelleen
```

Yleiset valinnat annetaan ennen alikomentoa:

- `--db polku.db`
- `--log-file polku.log`
- `-v` (debug-loki)

`collect`-komennon lisävalinnat:

- `--delay S`: pyyntöväli samaan sivustoon, oletus 3 s
- `--user-agent`

Loki kirjoitetaan konsoliin ja tiedostoon `logs/collector.log`. Tiedostoon kirjoitetaan
debug-taso, ja se kierrätetään 5 Mt välein.

### Lähteet

| id | Sivusto | URL-osoitteiden löytäminen | Reseptin jäsennys |
|---|---|---|---|
| `valio` | valio.fi | sivustokartta (listaus on JavaScript-sivu) | JSON-LD |
| `lidl` | reseptit.lidl.fi | listaus `/kategoriat/arkiruoka` → sivustokartta | JSON-LD (+ HTML, jos ohje puuttuu JSON-LD:stä) |
| `kruoka` | k-ruoka.fi | **estetty** (ks. alla) | JSON-LD |
| `arla` | arla.fi | listaus "Helppoa arkiruokaa" → sivustokartta | JSON-LD |
| `yhteishyva` | yhteishyva.fi | listaus → sivustokartta | JSON-LD |
| `snellman` | snellman.fi | listaus + sivutus `/page/N/` → sivustokartta | JSON-LD |
| `santamaria` | santamariaworld.com | listaus + `LoadMore?page=N` | JSON-LD (rikkinäinen, korjataan) |
| `sydanmerkki` | sydanmerkki.fi | listaus → sivustokartta | HTML |
| `martat` | martat.fi | sivustokartta (listaus on JavaScript-sivu) | HTML (vapaamuotoinen teksti) |

**K-Ruoka** palauttaa automaattisille pyynnöille HTTP 403:n ja CAPTCHA-tarkistuksen.
Näin käy myös robots.txt:n mainitsemalle sivustokartalle. Estoa ei ohiteta:

- Kerääjä merkitsee lähteen tilaan `blocked` ja jatkaa muihin lähteisiin.
- K-Ruokan reseptejä saa kerättyä vain sivuston luvalla tai virallisen rajapinnan
  kautta.

**Martat**: reseptit ovat vapaamuotoista tekstiä, joten jäsennin päättelee rivien
roolin rakenteesta:

- Ainekset tunnistetaan kappaleista ja `<div>`-riveistä.
- Ryhmäotsikot ovat omia rivejään, esimerkiksi "Liemi:" tai lihavoitu tai kursivoitu
  rivi.
- Valmistusvaiheet tulevat numeroiduista listoista tai "1. …"-riveistä.
- Vinkit ohitetaan.
- Sivun "Pääraaka-aineet"-listaa ei käytetä. Se on ravintolaskennan nimikkeistö eikä
  vastaa reseptin aineksia.
- Marttojen sivuilla ei ole valmistusaikoja.

### Miten kerääjä toimii

1. **URL-osoitteiden löytäminen**: Ensin luetaan lähteen listaussivut sivutusta
   seuraten. Sitten luetaan sivustojen robots.txt:ssä ilmoitetut sivustokartat.
   Löydetyt URL:t tallennetaan `crawl_queue`-tauluun.
2. **Haku**:
   - Jokainen pyyntö tarkistetaan robots.txt:tä vasten. Tulkki tukee
     jokerimerkkejä `*` ja `$` sekä `Crawl-delay`-asetusta.
   - Samaan sivustoon tehdään enintään yksi pyyntö 3 sekunnin välein, tai harvemmin,
     jos `Crawl-delay` vaatii.
   - Virheisiin 429 ja 5xx yritetään uudelleen kasvavalla viiveellä. `Retry-After`
     huomioidaan.
   - Vastaukset 401/403 ja CAPTCHA-sivut tulkitaan estoksi, eikä lähteestä haeta
     enempää.
3. **Jäsennys ja siistiminen**: Ensisijaisesti luetaan sivun schema.org/Recipe JSON-LD,
   muuten käytetään lähdekohtaista HTML-jäsennintä. Sen jälkeen:
   - ainesriveiltä poistetaan tuotemerkit
   - ainesluettelon väliotsikoista tehdään ryhmiä
   - reseptille päätellään yhtenäistetty ruokalaji (ks. alla).
4. **Tallennus ja duplikaatit**:
   - Sama URL (normalisoitu) → olemassa oleva resepti päivitetään. "Ei jatkossa"
     -merkintä säilyy päivityksessä.
   - Sama nimi samasta lähteestä eri URL:lla → duplikaatti, ei tallenneta
     (jonossa tila `duplicate`).
   - Sama nimi eri lähteestä → tallennetaan (eri resepti), mutta
     `possible_duplicate_of` osoittaa aiempaan.
   - Käyttäjän poistama resepti (jonossa tila `rejected`) ohitetaan aina.
5. **Jatkaminen**: Seuraavat tallentuvat heti:
   - URL-jono ja kunkin URL:n tila
   - listaus- tai sivustokarttahaun eteneminen (`sources.discovery_state`).

   Keskeytetty ajo (Ctrl+C, virhe, verkkokatko) jatkuu samalla komennolla. Jo
   kerättyjä ei haeta uudelleen ilman `--refresh`-valintaa.

### Tiedot ja puuttuvat tiedot

Jokaisesta ainesrivistä tallennetaan kaksi versiota:

- lähteen alkuperäinen rivi (`raw_text`)
- näytettävä rivi ilman tuotemerkkejä (`text`, ks. alla).

Näytettävä rivi jäsennetään määräksi (`quantity`, vaihteluväli `quantity_max`),
yksiköksi (`unit`) ja nimeksi vain, kun tulkinta on yksiselitteinen. Muuten määrä ja
yksikkö jäävät tyhjiksi (NULL). Mitään ei täydennetä tai arvata:

- Rivit ilman määrää, esimerkiksi "suolaa", "ripaus mustapippuria" tai "voita
  paistamiseen", tallennetaan kuten lähde ne ilmoittaa. Käyttöliittymässä ne ovat
  tavallisia ruksattavia rivejä.
- Ainesluettelon väliotsikot, kuten "Lisäksi" tai "Kastike:", tallennetaan ryhmiksi
  (`group_name`), ei aineksiksi.
- Lähteestä puuttuvat tiedot luetellaan kentässä `recipes.missing_fields`, esimerkiksi
  `["prep_time_min", "diets"]`.
- Annosmäärää (`servings`) ei merkitä puuttuvaksi, jos saanto on ilmoitettu muuna
  kuin annoksina, esimerkiksi "24 kpl" tai "10 palaa". Saanto on silloin tekstinä
  kentässä `servings_text`.
- Aika `PT0M` tulkitaan puuttuvaksi, koska osa sivustoista käyttää sitä tyhjän
  arvon merkkinä.
- Ruokavaliot tallennetaan vain, jos lähde ilmoittaa ne (`suitableForDiet`,
  avainsanat tai sivun merkinnät).
  - `recipe_diets.source_label` säilyttää lähteen oman merkinnän.
  - `diet` on kanoninen nimi: gluteeniton, laktoositon, vähälaktoosinen, maidoton,
    kananmunaton, kasvis, vegaaninen, …
  - Allergeeneja ei kerätä erikseen.
- Keräyspäivämäärät: `first_collected_at` (ensimmäinen) ja `collected_at`
  (viimeisin). Lähde ja alkuperäinen URL ovat sarakkeissa `source_id` ja `url`.

### Tuotemerkit ja yleisnimet

Ainekset näytetään yleisniminä, esimerkiksi:

- "25 g Arla® Meijerivoita" → "25 g voita"
- "1 purkki Santa Maria Cooking Sauce Spice Butter Chicken" → "1 purkki butter chicken -kastike"

Alkuperäinen rivi säilyy kentässä `raw_text`. Valmistusohjeista ja kuvauksesta
poistetaan valmistajien nimet, myös taivutetut ("Snellmanin"), sekä ®- ja ™-merkit.

Säännöt ovat tiedostossa `collector/brands.py`:

| Lista | Tehtävä | Esimerkki |
|---|---|---|
| `_PRODUCT_RULES` | tunnettu tuotenimi → yleisnimi (säännöllinen lauseke, tarkimmat ensin) | Apetina → salaattijuusto |
| `COMPANY_BRANDS` | valmistajien ja tuotesarjojen nimet poistetaan | Valio, Arla, Pirkka |
| `MARKETING` | markkinointisanat poistetaan riveiltä, joilta poistettiin tuotemerkki | Kunnon, original |
| `_ENGLISH_TERMS` | englanninkieliset tuotenimet suomennetaan | Fish Sauce → kalakastike |

Uuden säännön lisääminen:

1. `python -m collector brands` listaa rivit, joissa saattaa yhä olla tuotemerkki.
2. Lisää sääntö sopivaan listaan. Lisää myös esimerkkitapaus
   `tests/test_brands.py`-tiedoston `CASES`-sanastoon.
3. Aja testit. Aja sitten `python -m collector normalize`. Se käsittelee koko
   tietokannan uudelleen alkuperäisistä riveistä, eikä se tee verkkohakuja.

### Ruokalajit

Lähteet nimeävät ruokalajit kukin omalla tavallaan. Siksi reseptille tallennetaan
lähteen merkintöjen (`dish_type` ja kategoriat) lisäksi yhtenäistetty ruokalaji
`recipes.course`. Se on yksi seuraavista:

- Pääruoat
- Keitot
- Salaatit
- Lisukkeet
- Kastikkeet ja dipit
- Aamu- ja välipalat
- Leivonnaiset
- Jälkiruoat
- Juomat

Vastaavuudet ovat `_COURSE_ALIASES`-taulukossa tiedostossa `collector/normalize.py`.
Ensin katsotaan lähteen ruokalaji, sitten kategoriat järjestyksessä.

Jos lähteen merkinnöistä ei löydy vastinetta, ruokalaji jää tyhjäksi. Käyttöliittymä
näyttää sen muodossa "Ei tiedossa". Ruokalajia ei arvata reseptin nimestä. Uuden
merkinnän voi lisätä taulukkoon, minkä jälkeen ajetaan `python -m collector normalize`.

### Tietokannan rakenne

| Taulu | Sisältö |
|---|---|
| `sources` | lähteet, tila (`ok`/`blocked`/`error`) ja URL-haun eteneminen |
| `recipes` | nimi, URL, kuvaus, annokset, ajat (min), lähteen ruokalaji (`dish_type`), yhtenäistetty ruokalaji (`course`), tila (`status`: `active` tai `hidden` = "Ei jatkossa", muutosaika `status_changed_at`), kuvan URL, puuttuvat tiedot, keräysajat |
| `recipe_ingredients` | ainesosat: alkuperäinen rivi (`raw_text`), näytettävä rivi (`text`), määrä, yksikkö, nimi, ryhmä |
| `recipe_steps` | valmistusvaiheet (ja mahdollinen osio) |
| `recipe_categories` | kategoriat (`category`), keittiöt (`cuisine`) ja tunnisteet (`tag`) |
| `recipe_diets` | ruokavaliot |
| `crawl_queue` | URL-jono ja kunkin URL:n tila: `pending`, `done`, `failed`, `duplicate`, `not_recipe`, `disallowed` tai `rejected` (käyttäjä poisti reseptin) |
| `crawl_runs` | ajojen loki ja tilastot |
| `plans` | ruokalistat: voimassa oleva (`archived_at` tyhjä) ja vanhat |
| `plan_items` | ruokalistan paikat: resepti, rajaus (`choice`) ja lukitus (`locked`) |

Skeeman versio on tallennettu `PRAGMA user_version` -arvoon (nyt 3). Vanha
tietokanta päivitetään automaattisesti, kun kerääjä tai käyttöliittymä avaa sen.
Päivitys lisää puuttuvat sarakkeet, eikä olemassa olevia tietoja poisteta. Jos
tietokanta on luotu ennen tuotemerkkien poistoa, aja `python -m collector normalize`.

### Käyttöehdot ja kuvat

- Kerääjä noudattaa robots.txt:tä, käyttää maltillista pyyntöväliä eikä ohita
  kirjautumisia, CAPTCHA-tarkistuksia tai muita pääsyestoja.
- Resepteistä tallennetaan **vain kuvan URL**. Kuvia ei ladata eikä kopioida,
  koska niiden tekijänoikeudet kuuluvat sivustoille tai valokuvaajille. Jos kuvan
  tekijä on merkitty sivulle, se tallennetaan kenttään `image_credit`.
- Käyttöliittymä näyttää kuvan suoraan lähdesivustolta. Kuvaa haettaessa sivustolle
  ei kerrota, miltä sivulta pyyntö tulee (`referrerpolicy=no-referrer`).
- Tiedot on tarkoitettu henkilökohtaiseen käyttöön. Ennen julkaisua tai muuta
  jakelua tarkista kunkin sivuston käyttöehdot ja säilytä lähdeviittaukset.
  Sivustojen käyttöehtoja ei ole tarkistettu juridisesti.

### Uuden lähteen lisääminen

1. Tarkista sivuston robots.txt ja käyttöehdot.
2. Selvitä sivuston rakenne:
   - Mistä reseptien URL:t löytyvät: listaussivulta (onko sivutusta?) tai
     sivustokartasta?
   - Minkä säännöllisen lausekkeen mukaisia reseptien URL:t ovat?
   - Onko reseptisivulla `<script type="application/ld+json">`, jossa on
     `"@type": "Recipe"`?
3. Luo tiedosto `collector/sources/<id>.py`:

   ```python
   from .base import Source

   class EsimerkkiSource(Source):
       id = "esimerkki"                       # tunniste (--sources esimerkki)
       name = "Esimerkki"
       base_url = "https://www.esimerkki.fi"
       listing_urls = ["https://www.esimerkki.fi/reseptit/"]
       sitemap_urls = ["https://www.esimerkki.fi/sitemap.xml"]   # valinnainen
       sitemap_child_pattern = r"recipe"      # mitä sivustokartta-indeksin alikarttoja seurataan
       recipe_url_pattern = r"^https://www\.esimerkki\.fi/resepti/[^/?#]+/$"
   ```

   Ylikirjoitettavat metodit tarpeen mukaan:
   - `next_listing_url(html, page_url, page_no)`: sivutus, jos sivu ei käytä
     `rel="next"`-linkkiä (esim. `snellman.py`, `santamaria.py`).
   - `link_selector()`: CSS-valitsin reseptilinkeille, jos URL-kuvio ei yksin
     riitä (esim. `santamaria.py`).
   - `parse_recipe(html, url)`: oma jäsennys, jos JSON-LD:tä ei ole
     (`sydanmerkki.py`, `martat.py`). Palauta `Recipe`, tai `None`, jos sivu ei
     ole resepti. Muodosta ainekset `parsing.parse_ingredient`-funktiolla, jotta
     tuotemerkit poistuvat. Jos määrä ja nimi ovat sivulla erikseen, käytä
     `parse_amount_and_name`-funktiota. Väliotsikot ja ruokalaji käsitellään kaikille
     lähteille yhteisesti (`normalize.prepare_recipe`).
   - `postprocess(recipe, html)`: täydennykset JSON-LD-jäsennyksen jälkeen.
   - `repair_jsonld = True`, jos sivuston JSON-LD on rikkinäistä.
4. Lisää luokka listaan `SOURCES` tiedostossa `collector/sources/__init__.py`.
5. Kokeile ensin pienellä määrällä:
   `python -m collector -v collect --sources esimerkki --limit 3`. Tarkista tulos
   komennoilla `python -m collector show <id>` ja `stats`. Tarkista myös, löytääkö
   `python -m collector brands` uusia tuotemerkkejä.
   - Jos lähteen ruokalajimerkinnät ovat uusia, lisää ne `_COURSE_ALIASES`-taulukkoon.
