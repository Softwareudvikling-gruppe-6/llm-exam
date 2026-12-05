# Ten-film search, one embedding per film

Run against `tests/fixtures/ten_films.csv` with the score floor at 0.63. Each film was one embedding: title, crew, full cast, plot, and rating. The store tests passed, 3 of 3. These eight queries then ran against the embed server.

## Passed

- `Jagten` came back first.
- `Lars von Trier` returned nothing. None of the ten rows name him.

## Failed

`Thomas Vinterberg` returned no films. The rows say he directed *Jagten*, *Festen*, and *Druk*.

`Tobias Lindholm` returned no films. He wrote *Jagten* and *Druk*.

`1987` returned no films. *Babettes gæstebud* and *Pelle erobreren* are from that year.

`Oscar` returned no films. The plots of *Babettes gæstebud*, *Pelle erobreren*, and *En kongelig affære* mention an Oscar.

`Lucas` returned no films, so there was no first result. The *Jagten* cast line is `Mads Mikkelsen as Lucas`.

`Mads Mikkelsen` returned only *Jagten* and *Druk*. These five also credit him, and they stayed under 0.63:

- *Adams æbler*
- *De grønne slagtere*
- *Efter brylluppet*
- *En kongelig affære*
- *Blinkende lygter*

# Same ten films, one embedding per fact

Each fact is now its own embedding, and the title and year stay on it. A cast credit is `Jagten (2012). Mads Mikkelsen as Lucas.` The plot is split on sentences. The same eight queries were run again.

## Passed

- `Jagten` came back first.
- `Lucas` came back as *Jagten*.
- `Mads Mikkelsen` returned the seven films that credit him.
- `Thomas Vinterberg` returned *Jagten*, *Festen*, and *Druk*.
- `1987` returned *Babettes gæstebud* and *Pelle erobreren*.

## Still failing

`Tobias Lindholm` returned only *Jagten*. *Druk* lists the same writers and stayed under 0.63.

`Oscar` returned only *Pelle erobreren*. The plots of *Babettes gæstebud* and *En kongelig affære* also say Oscar, and those sentences stayed under 0.63.

`Lars von Trier` is in none of the ten rows, but the floor now lets other films through: *Festen*, *De grønne slagtere*, *Blinkende lygter*, *Druk*, and *Adams æbler*. Short chunks sit closer together, so 0.63 is no longer an empty result for a name that is not there.
