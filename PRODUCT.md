# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

FastAPI, SQLite, and locally served HTML, CSS and JavaScript.

## Product Purpose

Try the Pokédex handheld gameplay in a local browser: enter a nickname, choose one favorite, and look up any species from the live PokéAPI v2 catalog. Reloading returns to the saved trainer's home.

## Operating Context

One local simulator on a desktop or phone browser. The nickname picker, search and species screens use external D-pad, A and B controls instead of direct interaction with the LCD.

## Capabilities and Constraints

Phase 1 is loopback-only. The server proxies the live PokéAPI v2 for species data and Showdown sprites, caching responses on disk so previously viewed Pokémon work offline; unseen species need internet. Additional gameplay is out of scope. Audience beyond the local tester is not specified.

## Brand Commitments

Phase 1 pins a Game Boy-style 160×144 colour LCD, directional cursor and separate controls. This is the simulator only; a parent setup surface is not part of this milestone.

## Accessibility & Inclusion

Playable with keyboard and labeled touch controls, including clear focus and visible error and empty states.
