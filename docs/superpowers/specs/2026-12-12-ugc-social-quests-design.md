# Quest-uri UGC: clipuri ale fanilor → template-uri → folder pentru social, cu learning din vizualizări

Design, 12 decembrie 2026. Stare: **propus, așteaptă aprobarea**.
Marcaje: **(decis)** = spus de Matei; **(propunerea mea)** = ales de mine, se poate schimba.

## 1. De ce

Fanii filmează oricum concertele, dar clipurile rămân în galerii. Echipa de social a festivalului are nevoie de conținut nou zilnic și nu știe dinainte ce format prinde. Sistemul transformă quest-urile de filmare într-o sursă zilnică de clipuri gata de postat și învață din vizualizările reale ce format merită folosit.

Pentru juriu, legătura e directă. Criteriul Impact (30%) cere „mai multe vizualizări”. Site-ul numește „jackpot” exact acest subiect: „UGC-style videos, made automatically for TikTok and Instagram”.

## 2. Ce face (decis)

1. **Echipa de social scrie lista de quest-uri de filmare**, de exemplu „filmează refrenul de la Main Stage”.
2. **Echipa de social scrie lista de template-uri.** Un template e un fel de montaj: cadru, ritm, text, durată. Pornim cu în jur de 10.
3. **Fanul face quest-ul** și urcă clipul.
4. **Filtrul tehnic** aruncă clipurile care nu se pot folosi.
5. **Montajul:** un clip bun cu un artist pe scenă iese în mai multe variante, câte una pe template.
6. **OpusClip** dă fiecărei variante o notă de viralitate.
7. **Folderul** ajunge la echipa de social media.
8. **Learning-ul:** din numărul de vizualizări, sistemul învață ce template funcționează.

## 3. Obiective, non-obiective, anti-obiective

**Obiective**
- Un clip urcat de fan iese, fără intervenție umană, în mai multe variante gata de postat, toate marcate „AI-edited” (Art. 9.2).
- Echipa de social primește zilnic un folder ordonat, cu o recomandare clară: ce variantă să posteze.
- După ce echipa trece vizualizările, recomandarea se schimbă vizibil. În demo, asta se vede în câteva secunde, cu vizualizări simulate.

**Non-obiective (doar în pitch)**
- Postarea automată pe TikTok sau Instagram.
- Citirea automată a vizualizărilor din platforme (cere conturi business și aprobarea aplicației de către platforme).
- Detectarea automată a trendurilor de pe platforme.
- Template-uri care cer efecte noi de montaj în afară de cele de la §6.2.

**Anti-obiective** (ar fi un eșec chiar dacă tehnic merge)
- Să postăm sau să trimitem un clip fără acordul fanului.
- Să publicăm fețe în prim-plan ale unor oameni care n-au fost întrebați.
- Să arătăm pe scenă cifre de vizualizări ca reale când sunt simulate.
- Ca echipa de social să primească 10 variante pe clip, fără nicio recomandare. Asta ar fi muncă în plus, nu ajutor.

## 4. Constrângeri

- **Timp:** 24h de construcție, cu o echipă de 5–6 oameni. Felia trebuie să meargă live.
- **Regulament:**
  - Art. 9.5 interzice date personale ale oamenilor reali în uneltele AI. OpusClip e un AI găzduit, deci clipurile cu oameni reali nu i se trimit fără aprobarea organizatorilor. Până atunci, la OpusClip ajung doar clipuri de test și filmări ale echipei, cu acord.
  - Art. 9.1: nicio piesă sau imagine reală de artist fără permisiune.
  - Art. 9.2: tot ce e făcut cu AI e marcat.
- **OpusClip, neverificat:**
  - API-ul cere un plan plătit. Nota de viralitate (0–99, cu componentele hook, flow, trend) apare documentată doar pentru planurile Pro și Starter.
  - Un endpoint separat doar pentru notă apare pe blogul lor, nu l-am găsit în documentația API-ului.
  - OpusClip e gândit pentru video-uri lungi, iar variantele noastre au 7–30 s.
  - **Prima sarcină e un test cu cheia reală.** Fără acces, se folosește varianta de rezervă de la §6.4.
- **Serverul găzduit (AGENTS.md):**
  - Nu are GPU, deci randarea e lentă.
  - Nu are `data/` (filmări, piese).
  - Orice push pe `main` repornește aplicația și resetează demo-ul.
  - Randarea grea și demo-ul rulează pe laptopul cu GPU.
- **Viteza randării:** un montaj ia 6–14 s pe laptop. 10 variante × N clipuri e prea mult pentru un demo live, așa că se randează pe rând, în fundal (§6.2).

## 5. Variante de construcție

| | Cum | Avantaj | Dezavantaj |
|---|---|---|---|
| **A. Extindem ce există** (recomandat) | `ClipPipeline` primește lista de template-uri și randează variantele cu `autoedit.make_edit` parametrizat. Learning-ul și exportul sunt module noi. O pagină nouă `/social`. | Refolosește filtrul, potrivirea audio, montajul și eticheta, care sunt testate. Merge live în aplicația existentă. | Variantele nu pot face mai mult decât știe deja montajul nostru. |
| B. Lăsăm montajul pe OpusClip | Trimitem clipul la OpusClip și luăm înapoi clipurile tăiate, cu subtitrări și notă. | Arată „profesionist” și nu mai scriem noi montajul. | Depinde complet de un API neverificat și de Art. 9.5. Fără acces, nu avem nimic. Nici template-urile nu mai sunt ale echipei de social. |
| C. Job separat, dimineața | Un script rulează noaptea peste toate clipurile și scrie folderul. | Simplu, fără presiune de timp. | În demo nu se vede nimic live, iar Funcționalitatea (25%) se judecă pe live. |

**Recomand A.** E singura variantă care merge live chiar dacă OpusClip nu răspunde. Template-urile rămân ale echipei de social, iar OpusClip intră ca notă, nu ca fundație. **Așteaptă alegerea ta.**

## 6. Cum funcționează (varianta A)

### 6.1 Quest-urile și template-urile echipei de social

- Fișier nou `app/config/social.json`, cu două liste.
  - `quests[]`: `{id, title (≤40 caractere), body (≤140 caractere), set_id | zone_id}`. Intră în motor ca quest-uri de filmare `drop_your_clip` legate de setul sau zona respectivă (mecanism existent).
  - `templates[]`: `{id, name, description, params}`, cu parametrii de la §6.2.
- **(propunerea mea)** În 24h, echipa editează fișierul. Pagina `/social` le arată și permite pornirea sau oprirea unui template. Editarea completă din pagină rămâne pentru mai târziu.

### 6.2 Montajul pe template

`autoedit.make_edit` primește un `template` cu parametri pe care montajul îi știe deja sau aproape:

| Parametru | Valori | Există azi? |
|---|---|---|
| `duration_s` | 7, 15, 30 | da (`duration`) |
| `beats_per_shot` | 2, 4, 8 | aproape (azi e 4 sau 8, ales automat) |
| `punch_in` | 1.0, 1.15, 1.3 | aproape (azi e 1.15 fix, la cadrele impare) |
| `audio` | `clean` (piesa) / `own` (sunetul din clip) | da (cu piesă sau fără) |
| `caption_style` | `bottom` / `top_hook` / `none` | parțial (azi e doar jos) |
| `hook_text` | text scurt de deschidere, de la echipă | nu, e un câmp nou în overlay |
| `start_at` | `drop` (momentul cel mai puternic) / `start` | da (alege azi momentul cel mai puternic) |

Eticheta „AI-edited” rămâne pe toate variantele, oricare ar fi template-ul.

**(propunerea mea)** În config sunt 10 template-uri. Demo-ul live randează doar primele 4 pe clip, iar restul se randează în fundal, câte unul pe rând, după ce se termină clipurile noi.

### 6.3 Filtrul tehnic

Se folosește `rank.score_clip` (existent). Un clip trece dacă `score ≥ 0.35` **(propunerea mea; se calibrează pe clipurile de test)**. Dacă Jev e pornit (planul din `docs/superpowers/plans/2026-12-11-jev-clip-scoring.md`), clipurile marcate „de verificat” nu intră automat în folder.

### 6.4 Nota de viralitate

- **OpusClip** dă nota pentru fiecare variantă randată. Păstrăm nota totală (0–99) și componentele, dacă vin.
- **Rezerva:** dacă OpusClip nu răspunde sau nu avem acces, folosim o estimare locală (nota tehnică × energia sunetului în primele 2 s). Pe ecran apare „estimare locală”, nu „OpusClip”.
- Nota e doar punctul de plecare, înainte să existe vizualizări reale.

### 6.5 Recomandarea și learning-ul

- **Învățarea e pe template, nu pe clip.** Pentru fiecare template ținem o medie: la început, media notelor OpusClip; apoi, tot mai mult, vizualizările reale.
  - **(propunerea mea)** Media e Bayesiană: `(k × nota_medie + Σ log10(vizualizări+1)) / (k + n)`, pe aceeași scară și cu `k = 3`.
- **Pe fiecare clip recomandăm 2 variante:**
  - template-ul cu media cea mai bună;
  - template-ul cel mai puțin testat până acum, ca să testăm și template-urile noi.
- **Pe ecran** apare de ce s-a recomandat o variantă: „cel mai bun până acum” sau „îl testăm”.

### 6.6 Folderul pentru echipa de social

Pagina `/social` are un buton „Descarcă pachetul zilei”, care face un `.zip`:

```
Ziua-1/
  README.txt                          ce e în pachet, cum se trec vizualizările înapoi
  manifest.csv                        clip, fan (pseudonim), acord da/nu, set, artist, template, nota, sursa notei,
                                      recomandat (da/nu), motiv, text propus pentru postare
  <artist>/<clip_id>/
    original.mp4
    <template_id>.mp4                 fiecare variantă randată
```

În folder intră doar clipuri cu acord de folosire bifat la upload. **Acum nu există o bifă:** pagina fanului nu are niciuna, iar README spune doar că trimiterea clipului include permisiunea. **(propunerea mea)** Adăugăm pe pagina fanului o bifă explicită, „Festivalul poate posta clipul meu”. Upload-ul nu merge fără ea, iar câmpul `consent` se salvează în înregistrarea clipului. Trimiterea pe e-mail sau Drive rămâne doar în pitch.

### 6.7 Vizualizările înapoi (propunerea mea; confirmarea ta e încă deschisă)

- Pe `/social`, fiecare variantă recomandată are un rând: „postat? (da/nu)”, „vizualizări la 24h”.
- Când se salvează, learning-ul se actualizează pe loc.
- **În demo:** un buton „Simulează 24h” generează vizualizări pentru variantele postate, dintr-o „preferință ascunsă” a publicului pe template. Totul e marcat **SIM**. Recomandarea se mută vizibil spre template-ul preferat după 2–3 apăsări.

### 6.8 Ce vede fiecare

- **Fanul:** quest-ul, apoi „clipul tău a intrat în selecție”. Fanul primește înapoi o singură variantă, nu toate.
- **Organizatorul:** în panou, un rând nou în contorul de clipuri și un link spre `/social`.
- **Echipa de social:** pagina `/social` cu trei părți:
  1. **Template-uri:** pentru fiecare, media, numărul de postări și bara „cât de bine merge”.
  2. **Clipurile zilei:** variantele, nota și recomandarea.
  3. **Vizualizări:** câmpurile de completat, plus butonul de descărcare a pachetului.

## 7. Ce rămâne la alegerea celui care construiește

- Lista exactă și numele celor 10 template-uri (pornind de la parametrii de la §6.2).
- Pragul filtrului, calibrat pe cele 10 clipuri de test.
- Aspectul paginii `/social`, în stilul panoului organizatorului (deja restilizat).
- Ordinea randării în fundal.
- Formatul exact al răspunsului OpusClip, după testul cu cheia.

## 8. Întrebări deschise (ale tale)

1. Varianta de construcție: A (recomandat), B sau C?
2. Vizualizările înapoi: o pagină în care echipa le scrie, plus simulare în demo (propunerea mea)?
3. Avem un cont OpusClip plătit, sau îl cumpărăm? Fără el, demo-ul arată „estimare locală”.
