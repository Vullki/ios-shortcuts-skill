# Third-party notices

This skill is released under the [MIT License](LICENSE). Two of its data files are built from other open-source projects,
which are under the MIT License too.

## shortcuts-playground-plugin

- Files here: `assets/apple-actions.json` (action identifiers, names, fields and choices) and `assets/icons.json` (names of icon glyphs and colours)
- Source: [github.com/viticci/shortcuts-playground-plugin](https://github.com/viticci/shortcuts-playground-plugin), commit `2de03bf` of 2026-06-15, folder `claude/skills/shortcuts-playground/data`
- Changes: reduced to what this skill needs, joined with what 861 exported shortcuts contain, and stored in our own layout

## shortcutkit

- File here: `assets/apple-actions.json` (Apple's search words for the actions, which actions Apple no longer offers, and which
  form some fields take)
- Source: [github.com/frontboat/shortcutkit](https://github.com/frontboat/shortcutkit), commit `4103bf3` of 2026-11-11, folder `data`
- Changes: words that mislead left out, our own words added

## The license of both

```
MIT License

Copyright (c) 2026 Federico Viticci / MacStories
Copyright (c) 2026 frontboat

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
