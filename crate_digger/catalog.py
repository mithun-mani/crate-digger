"""Real albums used to build the synthetic history.

Each entry: artist, album, year, genre, tracks. Track lengths are invented.
"""

_RAW = """
Two Door Cinema Club|Tourist History|2010|indie rock|Cigarettes in the Theatre;Come Back Home;Do You Want It All?;This Is the Life;Something Good Can Work;I Can Talk;Undercover Martyn;What You Know;Eat That Up, It's Good for You;You're Not Stubborn
Radiohead|In Rainbows|2007|alternative rock|15 Step;Bodysnatchers;Nude;Weird Fishes / Arpeggi;All I Need;Faust Arp;Reckoner;House of Cards;Jigsaw Falling Into Place;Videotape
Radiohead|OK Computer|1997|alternative rock|Airbag;Paranoid Android;Subterranean Homesick Alien;Exit Music (For a Film);Let Down;Karma Police;Fitter Happier;Electioneering;Climbing Up the Walls;No Surprises;Lucky;The Tourist
Fleetwood Mac|Rumours|1977|rock|Second Hand News;Dreams;Never Going Back Again;Don't Stop;Go Your Own Way;Songbird;The Chain;You Make Loving Fun;I Don't Want to Know;Oh Daddy;Gold Dust Woman
Daft Punk|Discovery|2001|electronic|One More Time;Aerodynamic;Digital Love;Harder, Better, Faster, Stronger;Crescendolls;Nightvision;Superheroes;High Life;Something About Us;Voyager;Veridis Quo;Short Circuit;Face to Face;Too Long
Daft Punk|Random Access Memories|2013|electronic|Give Life Back to Music;The Game of Love;Giorgio by Moroder;Within;Instant Crush;Lose Yourself to Dance;Touch;Get Lucky;Beyond;Motherboard;Fragments of Time;Doin' It Right;Contact
Tame Impala|Currents|2015|psychedelic pop|Let It Happen;Nangs;The Moment;Yes I'm Changing;Eventually;Gossip;The Less I Know the Better;Past Life;Disciples;'Cause I'm a Man;Reality in Motion;Love/Paranoia;New Person, Same Old Mistakes
Frank Ocean|channel ORANGE|2012|r&b|Start;Thinkin Bout You;Fertilizer;Sierra Leone;Sweet Life;Not Just Money;Super Rich Kids;Pilot Jones;Crack Rock;Pyramids;Lost;White;Monks;Bad Religion;Pink Matter;Forrest Gump;End
Kendrick Lamar|good kid, m.A.A.d city|2012|hip hop|Sherane a.k.a Master Splinter's Daughter;Bitch, Don't Kill My Vibe;Backseat Freestyle;The Art of Peer Pressure;Money Trees;Poetic Justice;good kid;m.A.A.d city;Swimming Pools (Drank);Sing About Me, I'm Dying of Thirst;Real;Compton
The Strokes|Is This It|2001|indie rock|Is This It;The Modern Age;Soma;Barely Legal;Someday;Alone, Together;Last Nite;Hard to Explain;New York City Cops;Trying Your Luck;Take It or Leave It
Arctic Monkeys|AM|2013|indie rock|Do I Wanna Know?;R U Mine?;One for the Road;Arabella;I Want It All;No. 1 Party Anthem;Mad Sounds;Fireside;Why'd You Only Call Me When You're High?;Snap Out of It;Knee Socks;I Wanna Be Yours
Phoenix|Wolfgang Amadeus Phoenix|2009|indie pop|Lisztomania;1901;Fences;Love Like a Sunset Part I;Love Like a Sunset Part II;Lasso;Rome;Countdown;Girlfriend;Armistice
Vampire Weekend|Vampire Weekend|2008|indie pop|Mansard Roof;Oxford Comma;A-Punk;Cape Cod Kwassa Kwassa;M79;Campus;Bryn;One (Blake's Got a New Face);I Stand Corrected;Walcott;The Kids Don't Stand a Chance
MGMT|Oracular Spectacular|2007|psychedelic pop|Time to Pretend;Weekend Wars;The Youth;Electric Feel;Kids;4th Dimensional Transition;Pieces of What;Of Moons, Birds & Monsters;The Handshake;Future Reflections
Amy Winehouse|Back to Black|2006|soul|Rehab;You Know I'm No Good;Me & Mr Jones;Just Friends;Back to Black;Love Is a Losing Game;Tears Dry on Their Own;Wake Up Alone;Some Unholy War;He Can Only Hold Her;Addicted
Miles Davis|Kind of Blue|1959|jazz|So What;Freddie Freeloader;Blue in Green;All Blues;Flamenco Sketches
The Beatles|Abbey Road|1969|rock|Come Together;Something;Maxwell's Silver Hammer;Oh! Darling;Octopus's Garden;I Want You (She's So Heavy);Here Comes the Sun;Because;You Never Give Me Your Money;Sun King;Mean Mr. Mustard;Polythene Pam;She Came in Through the Bathroom Window;Golden Slumbers;Carry That Weight;The End;Her Majesty
Mac DeMarco|Salad Days|2014|indie rock|Salad Days;Blue Boy;Brother;Let Her Go;Goodbye Weekend;Let My Baby Stay;Passing Out Pieces;Treat Her Better;Chamber of Reflection;Go Easy;Jonny's Odyssey
Glass Animals|How to Be a Human Being|2016|indie pop|Life Itself;Youth;Season 2 Episode 3;Pork Soda;Mama's Gun;Cane Shuga;The Other Side of Paradise;Take a Slice;Poplar St;Agnes
"""

ALBUMS = [
    {
        "artist": artist,
        "album": album,
        "year": int(year),
        "genre": genre,
        "tracks": tracks.split(";"),
    }
    for artist, album, year, genre, tracks in (
        line.split("|") for line in _RAW.strip().splitlines()
    )
]
