// Package rooms assigns rooms to parties of guests.
package rooms

import "errors"

// ErrFull means that no room holds the party.
var ErrFull = errors.New("no room holds this many guests")

// Room is an assigned room.
type Room struct {
	Name string `json:"name"`
	Beds int    `json:"beds"`
}

// Assign gives a party the room it asked for, or any room.
func Assign(guests int, wanted *string) (Room, error) {
	if guests > 4 {
		return Room{}, ErrFull
	}
	name := "any"
	if wanted != nil {
		name = *wanted
	}
	return Room{Name: name, Beds: guests}, nil
}
