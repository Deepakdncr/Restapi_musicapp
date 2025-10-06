from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from functools import wraps
import uuid

app = Flask(__name__)

app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql+mysqlconnector://root:root@localhost/musicdb'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

app.config["JWT_SECRET_KEY"] = "music-app-super-secret-key"
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=24)

db = SQLAlchemy(app)
jwt = JWTManager(app)

class User(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='user')  # 'user' or 'admin'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

class Artist(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    bio = db.Column(db.Text)
    genre = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Album(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = db.Column(db.String(200), nullable=False)
    artist_id = db.Column(db.String(36), db.ForeignKey('artist.id'), nullable=False)
    release_year = db.Column(db.Integer)
    genre = db.Column(db.String(100))
    cover_image = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    artist = db.relationship('Artist', backref=db.backref('albums', lazy=True))

class Review(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    album_id = db.Column(db.String(36), db.ForeignKey('album.id'), nullable=False)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1-5 stars
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    album = db.relationship('Album', backref=db.backref('reviews', lazy=True))
    user = db.relationship('User', backref=db.backref('reviews', lazy=True))

def admin_required(f):
    @wraps(f)
    @jwt_required()
    def decorated_function(*args, **kwargs):
        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id)
        if not user or user.role != 'admin':
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function

@app.errorhandler(404)
def handle_404(err):
    return jsonify({"error": "Resource not found"}), 404

@app.errorhandler(500)
def handle_500(err):
    return jsonify({"error": "Internal server error"}), 500

@app.errorhandler(422)
def handle_422(err):
    return jsonify({"error": "Unprocessable entity"}), 422

@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('password') or not data.get('email'):
        return jsonify({"error": "Username, email and password required"}), 400
    
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username already exists"}), 400
    
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email already registered"}), 400
    
    user = User(
        username=data['username'],
        email=data['email'],
        password_hash=generate_password_hash(data['password']),
        role=data.get('role', 'user')
    )
    
    db.session.add(user)
    db.session.commit()
    
    return jsonify({
        "message": "User registered successfully",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role
        }
    }), 201

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Username and password required"}), 400
    
    user = User.query.filter_by(username=data['username']).first()
    
    if not user or not check_password_hash(user.password_hash, data['password']):
        return jsonify({"error": "Invalid credentials"}), 401
    
    access_token = create_access_token(identity=user.id)
    return jsonify({
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role
        }
    }), 200

@app.route('/artists', methods=['GET'])
def get_artists():
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    genre = request.args.get('genre', type=str)
    
    query = Artist.query
    
    if genre:
        query = query.filter(Artist.genre.ilike(f'%{genre}%'))
    
    artists_paginated = query.order_by(Artist.name.asc()).paginate(
        page=page, per_page=limit, error_out=False
    )
    
    artists_list = [{
        "id": artist.id,
        "name": artist.name,
        "genre": artist.genre,
        "bio": artist.bio,
        "album_count": len(artist.albums)
    } for artist in artists_paginated.items]
    
    return jsonify({
        "artists": artists_list,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": artists_paginated.total,
            "pages": artists_paginated.pages
        }
    })

@app.route('/artists', methods=['POST'])
@admin_required
def create_artist():
    data = request.get_json()
    
    if not data or not data.get('name'):
        return jsonify({"error": "Artist name is required"}), 400
    
    artist = Artist(
        name=data['name'],
        bio=data.get('bio'),
        genre=data.get('genre')
    )
    
    db.session.add(artist)
    db.session.commit()
    
    return jsonify({
        "message": "Artist created successfully",
        "artist": {
            "id": artist.id,
            "name": artist.name,
            "genre": artist.genre,
            "bio": artist.bio
        }
    }), 201

@app.route('/albums', methods=['GET'])
def get_albums():
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    genre = request.args.get('genre', type=str)
    artist_id = request.args.get('artist_id', type=str)
    year = request.args.get('year', type=int)
    
    query = Album.query.join(Artist)
    
    if genre:
        query = query.filter(Album.genre.ilike(f'%{genre}%'))
    if artist_id:
        query = query.filter(Album.artist_id == artist_id)
    if year:
        query = query.filter(Album.release_year == year)
    
    albums_paginated = query.order_by(Album.release_year.desc()).paginate(
        page=page, per_page=limit, error_out=False
    )
    
    albums_list = [{
        "id": album.id,
        "title": album.title,
        "artist": {
            "id": album.artist.id,
            "name": album.artist.name
        },
        "release_year": album.release_year,
        "genre": album.genre,
        "cover_image": album.cover_image,
        "average_rating": calculate_average_rating(album.id),
        "review_count": len(album.reviews)
    } for album in albums_paginated.items]
    
    return jsonify({
        "albums": albums_list,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": albums_paginated.total,
            "pages": albums_paginated.pages
        }
    })

@app.route('/albums', methods=['POST'])
@admin_required
def create_album():
    data = request.get_json()
    
    if not data or not data.get('title') or not data.get('artist_id'):
        return jsonify({"error": "Title and artist_id are required"}), 400
    
    # Check if artist exists
    artist = Artist.query.get(data['artist_id'])
    if not artist:
        return jsonify({"error": "Artist not found"}), 404
    
    album = Album(
        title=data['title'],
        artist_id=data['artist_id'],
        release_year=data.get('release_year'),
        genre=data.get('genre'),
        cover_image=data.get('cover_image')
    )
    
    db.session.add(album)
    db.session.commit()
    
    return jsonify({
        "message": "Album created successfully",
        "album": {
            "id": album.id,
            "title": album.title,
            "artist": {
                "id": artist.id,
                "name": artist.name
            },
            "release_year": album.release_year,
            "genre": album.genre
        }
    }), 201

@app.route('/albums/<album_id>', methods=['GET'])
def get_album(album_id):
    album = Album.query.get(album_id)
    if not album:
        return jsonify({"error": "Album not found"}), 404
    
    reviews = Review.query.filter_by(album_id=album_id).order_by(Review.created_at.desc()).limit(5).all()
    
    return jsonify({
        "album": {
            "id": album.id,
            "title": album.title,
            "artist": {
                "id": album.artist.id,
                "name": album.artist.name,
                "genre": album.artist.genre
            },
            "release_year": album.release_year,
            "genre": album.genre,
            "cover_image": album.cover_image,
            "average_rating": calculate_average_rating(album.id),
            "review_count": len(album.reviews)
        },
        "recent_reviews": [{
            "id": review.id,
            "rating": review.rating,
            "comment": review.comment,
            "user": {
                "username": review.user.username
            },
            "created_at": review.created_at.isoformat()
        } for review in reviews]
    })

@app.route('/albums/<album_id>/reviews', methods=['GET'])
def get_album_reviews(album_id):
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 10, type=int)
    
    album = Album.query.get(album_id)
    if not album:
        return jsonify({"error": "Album not found"}), 404
    
    reviews_paginated = Review.query.filter_by(album_id=album_id).order_by(
        Review.created_at.desc()
    ).paginate(page=page, per_page=limit, error_out=False)
    
    reviews_list = [{
        "id": review.id,
        "rating": review.rating,
        "comment": review.comment,
        "user": {
            "username": review.user.username
        },
        "created_at": review.created_at.isoformat(),
        "updated_at": review.updated_at.isoformat()
    } for review in reviews_paginated.items]
    
    return jsonify({
        "reviews": reviews_list,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": reviews_paginated.total,
            "pages": reviews_paginated.pages
        }
    })

@app.route('/albums/<album_id>/reviews', methods=['POST'])
@jwt_required()
def create_review(album_id):
    data = request.get_json()
    
    if not data or data.get('rating') is None:
        return jsonify({"error": "Rating is required"}), 400
    
    rating = data['rating']
    if not isinstance(rating, int) or rating < 1 or rating > 5:
        return jsonify({"error": "Rating must be an integer between 1 and 5"}), 400
    
    album = Album.query.get(album_id)
    if not album:
        return jsonify({"error": "Album not found"}), 404
    
    user_id = get_jwt_identity()
    
    existing_review = Review.query.filter_by(album_id=album_id, user_id=user_id).first()
    if existing_review:
        return jsonify({"error": "You have already reviewed this album"}), 400
    
    review = Review(
        album_id=album_id,
        user_id=user_id,
        rating=rating,
        comment=data.get('comment', '')
    )
    
    db.session.add(review)
    db.session.commit()
    
    return jsonify({
        "message": "Review created successfully",
        "review": {
            "id": review.id,
            "rating": review.rating,
            "comment": review.comment,
            "album_id": review.album_id
        }
    }), 201

@app.route('/reviews/<review_id>', methods=['PUT'])
@jwt_required()
def update_review(review_id):
    data = request.get_json()
    
    review = Review.query.get(review_id)
    if not review:
        return jsonify({"error": "Review not found"}), 404
    
    user_id = get_jwt_identity()
    if review.user_id != user_id:
        return jsonify({"error": "You can only edit your own reviews"}), 403
    
    if 'rating' in data:
        rating = data['rating']
        if not isinstance(rating, int) or rating < 1 or rating > 5:
            return jsonify({"error": "Rating must be an integer between 1 and 5"}), 400
        review.rating = rating
    
    if 'comment' in data:
        review.comment = data['comment']
    
    review.updated_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({
        "message": "Review updated successfully",
        "review": {
            "id": review.id,
            "rating": review.rating,
            "comment": review.comment
        }
    })

@app.route('/reviews/<review_id>', methods=['DELETE'])
@jwt_required()
def delete_review(review_id):
    review = Review.query.get(review_id)
    if not review:
        return jsonify({"error": "Review not found"}), 404
    
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    
    if review.user_id != user_id and user.role != 'admin':
        return jsonify({"error": "You can only delete your own reviews"}), 403
    
    db.session.delete(review)
    db.session.commit()
    
    return jsonify({"message": "Review deleted successfully"})

def calculate_average_rating(album_id):
    reviews = Review.query.filter_by(album_id=album_id).all()
    if not reviews:
        return None
    return sum(review.rating for review in reviews) / len(reviews)

@app.route('/', methods=['GET'])
def api_documentation():
    return jsonify({
        "message": "Music App API",
        "version": "1.0.0",
        "endpoints": {
            "auth": {
                "POST /register": "Register new user",
                "POST /login": "Login and get JWT token"
            },
            "artists": {
                "GET /artists": "Browse artists (with pagination)",
                "POST /artists": "Create artist (admin only)"
            },
            "albums": {
                "GET /albums": "Browse albums (with filtering)",
                "POST /albums": "Create album (admin only)",
                "GET /albums/<id>": "Get album details"
            },
            "reviews": {
                "GET /albums/<id>/reviews": "Get album reviews",
                "POST /albums/<id>/reviews": "Create review (authenticated)",
                "PUT /reviews/<id>": "Update review (owner only)",
                "DELETE /reviews/<id>": "Delete review (owner or admin)"
            }
        }
    })

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)