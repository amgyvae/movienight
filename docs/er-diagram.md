# ER diagram of Movie Night

Entity-Relationship diagram of all Django models (generated from the models, see `apps/*/models.py`).
GitHub, GitLab and VS Code (Markdown Preview Mermaid Support) render it automatically.

Relations: `||--o|` one-to-one, `}o--||` many-to-one (the FK is on the left side),
`}o--o|` optional many-to-one, `}o--o{` many-to-many.

```mermaid
erDiagram
    User {
        BigAuto id PK
        Char password
        DateTime last_login
        Boolean is_superuser
        DateTime created_at
        DateTime updated_at
        Char email UK
        Char username UK
        File avatar
        Char letterboxd_username
        Text bio
        Boolean is_staff
        Boolean is_active
        Char preferred_language
        Boolean is_email_verified
    }
    Friendship {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey from_user FK
        ForeignKey to_user FK
        Char status
    }
    Genre {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        Integer tmdb_id UK
        Char name
        Char name_ru
        Char name_kk
    }
    Person {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        Integer tmdb_id UK
        Char name
        Char known_for
    }
    Movie {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        Integer tmdb_id UK
        Char title
        Char title_ru
        Char title_kk
        Char original_title
        PositiveBigInteger year
        PositiveInteger runtime
        Text overview
        Text overview_ru
        Text overview_kk
        Char poster_path
        Float tmdb_rating
        Float popularity
    }
    MovieCredit {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey movie FK
        ForeignKey person FK
        Char role
        PositiveBigInteger order
    }
    UserRating {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey user FK
        ForeignKey movie FK
        Float raw_rating
        Float normalized_rating
        Char source
        Date watched_at
        Text review
    }
    ImportJob {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey user FK
        Char source
        File file
        Char status
        PositiveInteger total
        PositiveInteger matched
        PositiveInteger failed
    }
    UnmatchedEntry {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        Char reason
        Date watched_at
        Text review
        ForeignKey job FK
        Char title
        PositiveInteger year
        Float raw_rating
        ForeignKey resolved_movie FK
    }
    TasteProfile {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey user FK
        ForeignKey genre FK
        ForeignKey person FK
        Float weight
    }
    WatchlistItem {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey user FK
        ForeignKey movie FK
        Boolean is_watched
    }
    Room {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        Char name
        ForeignKey owner FK
        Char code UK
        Char status
    }
    RoomMember {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey room FK
        ForeignKey user FK
        Boolean is_ready
    }
    VotingSession {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey room FK
        PositiveInteger round_number
        Char status
        DateTime expires_at
        DateTime finished_at
    }
    Candidate {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey session FK
        ForeignKey movie FK
        Float group_score
        PositiveInteger position
    }
    Vote {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        ForeignKey candidate FK
        ForeignKey user FK
        Char value
    }
    Result {
        BigAuto id PK
        DateTime created_at
        DateTime updated_at
        OneToOne session FK
        ForeignKey movie FK
        PositiveInteger likes_count
    }
    Friendship }o--|| User : "from_user"
    Friendship }o--|| User : "to_user"
    Movie }o--o{ Genre : "genres"
    Movie }o--o{ Person : "people"
    MovieCredit }o--|| Movie : "movie"
    MovieCredit }o--|| Person : "person"
    UserRating }o--|| User : "user"
    UserRating }o--|| Movie : "movie"
    ImportJob }o--|| User : "user"
    UnmatchedEntry }o--|| ImportJob : "job"
    UnmatchedEntry }o--o| Movie : "resolved_movie"
    TasteProfile }o--|| User : "user"
    TasteProfile }o--o| Genre : "genre"
    TasteProfile }o--o| Person : "person"
    WatchlistItem }o--|| User : "user"
    WatchlistItem }o--|| Movie : "movie"
    Room }o--|| User : "owner"
    RoomMember }o--|| Room : "room"
    RoomMember }o--|| User : "user"
    VotingSession }o--|| Room : "room"
    Candidate }o--|| VotingSession : "session"
    Candidate }o--|| Movie : "movie"
    Vote }o--|| Candidate : "candidate"
    Vote }o--|| User : "user"
    Result ||--o| VotingSession : "session"
    Result }o--|| Movie : "movie"
```
