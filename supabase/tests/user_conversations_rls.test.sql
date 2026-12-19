BEGIN;

SELECT plan(11);

SET LOCAL ROLE authenticated;
SELECT set_config(
    'request.jwt.claims',
    '{"role":"authenticated","iss":"https://auth.example/","sub":"auth0|alice"}',
    true
);
SELECT lives_ok(
    $$INSERT INTO public.user_conversations
        (owner_issuer, owner_subject, title)
      VALUES ('https://auth.example/', 'auth0|alice', 'Alice private')
      RETURNING id$$,
    'Alice can create a conversation for herself'
);
SELECT is(
    (SELECT count(*)::integer FROM public.user_conversations),
    1,
    'Alice can read her own conversation'
);

SELECT set_config(
    'request.jwt.claims',
    '{"role":"authenticated","iss":"https://auth.example/","sub":"auth0|bob"}',
    true
);
SELECT is(
    (SELECT count(*)::integer FROM public.user_conversations),
    0,
    'Bob cannot read Alice conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.user_conversations
        (owner_issuer, owner_subject, title)
      VALUES ('https://auth.example/', 'auth0|alice', 'Spoofed owner')$$,
    '42501',
    NULL,
    'Bob cannot insert a row owned by Alice'
);
SELECT is(
    (WITH changed AS (
        UPDATE public.user_conversations SET title = 'Stolen'
        RETURNING id
     )
     SELECT count(*)::integer FROM changed),
    0,
    'Bob cannot update Alice conversation'
);
SELECT is(
    (WITH removed AS (
        DELETE FROM public.user_conversations RETURNING id
     )
     SELECT count(*)::integer FROM removed),
    0,
    'Bob cannot delete Alice conversation'
);

SELECT set_config(
    'request.jwt.claims',
    '{"role":"authenticated","iss":"https://auth.example/","sub":"auth0|alice"}',
    true
);
SELECT lives_ok(
    $$UPDATE public.user_conversations
      SET title = 'Alice updated'
      WHERE owner_subject = 'auth0|alice'$$,
    'Alice can update her own conversation'
);
SELECT throws_ok(
    $$UPDATE public.user_conversations
      SET owner_subject = 'auth0|bob'
      WHERE owner_subject = 'auth0|alice'$$,
    '42501',
    NULL,
    'Alice cannot transfer ownership by editing the owner claim'
);
SELECT is(
    (SELECT title FROM public.user_conversations),
    'Alice updated',
    'The rejected ownership change leaves Alice row unchanged'
);
SELECT lives_ok(
    $$DELETE FROM public.user_conversations
      WHERE owner_subject = 'auth0|alice' RETURNING id$$,
    'Alice can delete her own conversation'
);

SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', true);
SELECT throws_ok(
    $$SELECT * FROM public.user_conversations$$,
    '42501',
    NULL,
    'Anonymous users have no table access'
);

SELECT * FROM finish();
ROLLBACK;
