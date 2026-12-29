# SpeechProbe (MAR-318, throwaway)

A test app, not part of Marcel. It lives on the branch `story/MAR-318`, which never lands.

It answers, on a real iPhone: can Dutch (nl-NL, nl-BE), English and mixed speech become text **on the phone
only**, with Apple's older recogniser (iOS 18) and the speech analyser (iOS 26); how many words come out wrong;
how long the final text takes after the last word; whether the phone notices by itself that a sentence ended
(silence after speech, 0.6 to 1.5 s); and how Apple's Dutch and English voices sound.

- No audio is kept: each buffer goes into the recogniser and is dropped.
- Nothing is sent: the app has no network code. The older recogniser is forced to the phone
  (`requiresOnDeviceRecognition`); a language it cannot do on the phone is refused, never sent to Apple.
- The one download is Apple's own speech model, by a button on the first tab. It fetches a model and sends no voice.
- The Results tab has a text summary with "Copy all": words and numbers only.

```
make test    # the word-error measure's tests, on the Mac
make sim     # build for the simulator
make phone   # build for an iPhone
```

In the simulator (iOS 26.4) only en-GB could run on the phone only, the speech analyser said "not supported"
for every language, and Apple's voices never answered, so speech itself can only be tried on a real iPhone.
