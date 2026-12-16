# hophio-data

Nightly lightened GTFS timetables by region for the HOPHIO app – Finland, Norway and Sweden.

Every night the sources below are downloaded, cut into regions (maakunnat, fylker, län, plus trains and
intercity per country), trimmed to the next 60 days, cleared of map shapes, air and demand-responsive taxi
trips, and repeated runs are folded into one trip. Each region is checked before it is published.
Files: the `latest` release – one zip per region and `manifest.json`.

## Sources and licences
- Finland: HSL, Tampereen kaupunki / Nysse, Föli, Waltti cities, Fintraffic / digitraffic.fi trains, Traficom regional buses (VARELY) via © Digitransit – CC BY 4.0
- Norway: Entur – NLOD
- Sweden: Trafiklab / Samtrafiken (GTFS Sweden 3) – CC0
- Region borders: Statistics Finland (CC BY 4.0), Kartverket via robhop/fylker-og-kommuner, okfse/sweden-geojson

The data here is changed from the originals (regions, 60 days, folded repeats). For the originals and
their terms, see the sources.
