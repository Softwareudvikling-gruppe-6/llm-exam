# Learnings

## Challenges

Each film is stored as one embedding. That embedding holds the title, the director, the writers, the full cast, the plot, and the rating.

A short question is then close to many Danish films at once. The scores sit in a narrow band, so a floor of 0.63 keeps a large set, and the cap of 10 keeps only the top of that set.

Asking `jagten` returns the film itself at 0.714, because the title is the start of the embedding. The next embedding is *Jagtsæson* at 0.634, a different film whose title is close to the same word.

Asking `mads mikkelsen` does not return the films that credit him. The top embeddings were:

- 0.683 *Min søsters børn vælter Nordjylland*, which does not name him
- 0.682 *Sandheden om mænd*, which has `Thure Lindhardt as Mads` and `Mads Reuther as Mads 17 år`

The *Jagten* embedding does contain `Mads Mikkelsen as Lucas`, but that name is a few words inside a long record. The question about the name ranks other films higher, and the model then says he is not in the embeddings it was given.

An empty embedding list used to be sent to the model, which then invented a film. A question with no embeddings now stops before the model is called.

The first CUDA container was started on the normal runtime, so the 4B model ran on the CPU. The NVIDIA runtime is what places `llama-server` on the GPU.

## Ten films, one embedding each

`tests/fixtures/ten_films.csv` is ten rows from the full file. With one embedding per film and a floor of 0.63:

- `Jagten` came back first.
- `Lars von Trier` returned nothing. None of the ten rows name him.
- `Thomas Vinterberg`, `Tobias Lindholm`, `1987`, `Oscar`, and `Lucas` returned nothing.
- `Mads Mikkelsen` returned *Jagten* and *Druk*. *Adams æbler*, *De grønne slagtere*, *Efter brylluppet*, *En kongelig affære*, and *Blinkende lygter* also credit him, and they stayed under 0.63.

## Ten films, one embedding per fact

Each fact is now its own embedding, and the title and year stay on it: `Jagten (2012). Mads Mikkelsen as Lucas.` The plot is split into sentences. The same eight queries then did this:

- `Jagten`, `Lucas`, `Mads Mikkelsen`, `Thomas Vinterberg`, and `1987` came back as the rows say they should.
- `Tobias Lindholm` returned only *Jagten*. *Druk* lists the same writers, `Thomas Vinterberg, Tobias Lindholm`, and stayed under 0.63.
- `Oscar` returned only *Pelle erobreren*. The plots of *Babettes gæstebud* and *En kongelig affære* also say Oscar, and those sentences stayed under 0.63.
- `Lars von Trier` is in none of the ten rows, but *Festen*, *De grønne slagtere*, *Blinkende lygter*, *Druk*, and *Adams æbler* now clear 0.63. Short embeddings sit closer together, so the floor that used to mean "this name is not here" no longer does.

## Still to improve

The title and year are part of the vector. Two writer lines with the same names can land on opposite sides of 0.63 because one title is *Jagten* and the other is *Druk*.

A plot sentence can still be long. *Pelle erobreren* has a short sentence that says Oscar. The Oscar sentences in *Babettes gæstebud* and *En kongelig affære* are longer, and they stay under the floor.

The floor and the cap were chosen for one long embedding per film. A short embedding that does not contain the name can now clear 0.63, and several embeddings from one film can fill the cap of 10.

With RAG switched off, the question goes to the model alone. That answer is not tied to the embeddings, and for *Festen* it named the wrong director.

## Continuous chat

The ask endpoint is one completion. A continuous chat would let someone stay on a film or an actor and ask the next question about the same thing.

Each extra turn has to keep the earlier questions, the earlier answers, and the embeddings retrieved for them. The context window is 8192 tokens now. That window, and the cache that grows with it, has to get larger as the chat gets longer. The answering model is Gemma 3 4B Q8 with a 1B draft, and both are on the GPU. The card has 8GB of VRAM, and the weights already occupy most of it, so there is little room left to lengthen the context.
